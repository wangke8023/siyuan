import Foundation
import CryptoKit
import SQLite3
import Darwin

public enum VaultReadError: Error { case unsafePath, database, unavailable, expired, changed, malformed }
public struct CredentialMetadata: Identifiable, Hashable, Sendable {
    public let namespace: String
    public let name: String
    public let version: Int64
    public let kind: String
    public let expires: Int64?
    public let created: String
    public let purpose: String
    public let categoryID: String?
    public let classificationRevision: Int64
    public init(namespace:String,name:String,version:Int64,kind:String,expires:Int64?,created:String,
                purpose:String="unclassified",categoryID:String?=nil,classificationRevision:Int64=0) {
        self.namespace=namespace;self.name=name;self.version=version;self.kind=kind;self.expires=expires;self.created=created
        self.purpose=purpose;self.categoryID=categoryID;self.classificationRevision=classificationRevision
    }
    public var id: String { "secret://\(namespace)/\(name)" }
    public var isExpired: Bool { expires.map { $0 <= Int64(Date().timeIntervalSince1970) } ?? false }
}

public struct CredentialCategory: Identifiable, Hashable, Sendable {
    public let id:String
    public let name:String
    public let revision:Int64
}
public struct BrowserCategory: Identifiable, Hashable, Sendable {
    public let id:String
    public let name:String
    public let updatedAt:Int64
    public let deleted:Bool
    public let recordCount:Int64
}
public struct BrowserCategoryCollection: Identifiable, Hashable, Sendable {
    public let id:String
    public let revision:Int64
    public let categories:[BrowserCategory]
}
public enum CredentialPurpose {
    public static let options:[(id:String,title:String)] = [
        ("unclassified","未分类"),("password","账号密码"),("api-key","API Key"),("access-token","访问令牌"),
        ("cloud-credential","云平台 AK/SK"),("ssh-key","SSH 私钥"),("tls-key","TLS 私钥"),
        ("signing-key","签名密钥"),("encryption-key","加密密钥"),("database-credential","数据库凭据"),
        ("service-account","服务账号"),("session-cookie","登录会话"),("other","其他")
    ]
    public static func label(_ id:String)->String {options.first{$0.id==id}?.title ?? "未分类"}
    public static func valid(_ id:String)->Bool {options.contains{$0.id==id}}
}

// The native owner app, not Electron/HTTP/MCP, may consume these bytes. Its
// caller must authenticate the owner before each explicit reveal or copy.
public struct OwnerVault: Sendable {
    public let directory: URL
    public static var defaultDirectory: URL { FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/SiYuanAgentHub/secure-vault",isDirectory:true) }
    public init(directory:URL=defaultDirectory){self.directory=directory}
    private func check(_ path:URL, directory:Bool=false) throws {
        var info=stat()
        guard lstat(path.path,&info)==0, info.st_uid==getuid(), (info.st_mode & 0o077)==0,
            (info.st_mode & S_IFMT)==(directory ? S_IFDIR:S_IFREG) else { throw VaultReadError.unsafePath }
    }
    private func open(readOnly: Bool = true) throws -> OpaquePointer {
        try check(directory,directory:true); let path=directory.appendingPathComponent("vault.sqlite3");try check(path)
        var db:OpaquePointer?
        guard sqlite3_open_v2(path.path,&db,(readOnly ? SQLITE_OPEN_READONLY : SQLITE_OPEN_READWRITE)|SQLITE_OPEN_FULLMUTEX,nil)==SQLITE_OK,let db else { if let db{sqlite3_close(db)};throw VaultReadError.database }
        sqlite3_busy_timeout(db,3000);return db
    }
    private func statement(_ db:OpaquePointer,_ sql:String) throws -> OpaquePointer {
        var s:OpaquePointer?;guard sqlite3_prepare_v2(db,sql,-1,&s,nil)==SQLITE_OK,let s else{throw VaultReadError.database};return s
    }
    private func bind(_ statement:OpaquePointer,_ index:Int32,_ text:String)throws {
        let transient=unsafeBitCast(-1,to:sqlite3_destructor_type.self)
        guard sqlite3_bind_text(statement,index,text,-1,transient)==SQLITE_OK else{throw VaultReadError.database}
    }
    private func string(_ s:OpaquePointer,_ column:Int32)throws -> String {
        guard let c=sqlite3_column_text(s,column),let text=String(validatingUTF8:UnsafeRawPointer(c).assumingMemoryBound(to:CChar.self))else{throw VaultReadError.malformed};return text
    }
    private func tableExists(_ db:OpaquePointer,_ name:String)throws->Bool {
        let q=try statement(db,"SELECT 1 FROM sqlite_master WHERE type='table' AND name=?");defer{sqlite3_finalize(q)}
        try bind(q,1,name);return sqlite3_step(q)==SQLITE_ROW
    }
    private func bindOptional(_ q:OpaquePointer,_ index:Int32,_ text:String?)throws {
        if let text {try bind(q,index,text)}else{guard sqlite3_bind_null(q,index)==SQLITE_OK else{throw VaultReadError.database}}
    }
    private func metadata(_ s:OpaquePointer,classified:Bool=false)throws->CredentialMetadata {
        let ns=try string(s,0),name=try string(s,1)
        let allowed=CharacterSet(charactersIn:"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.")
        guard !ns.isEmpty,!name.isEmpty,ns.count<=96,name.count<=96,ns.unicodeScalars.allSatisfy(allowed.contains),name.unicodeScalars.allSatisfy(allowed.contains) else{throw VaultReadError.malformed}
        let kind=try string(s,3),version=sqlite3_column_int64(s,2);guard ["text","json","binary"].contains(kind),version>0 else{throw VaultReadError.malformed}
        let purpose=classified ? try string(s,6):"unclassified"
        let category=classified && sqlite3_column_type(s,7) != SQLITE_NULL ? try string(s,7):nil
        let revision=classified ? sqlite3_column_int64(s,8):0
        guard CredentialPurpose.valid(purpose),revision>=0,revision<=9007199254740991,
              category==nil || validCategoryID(category!) else{throw VaultReadError.malformed}
        return CredentialMetadata(namespace:ns,name:name,version:version,kind:kind,expires:sqlite3_column_type(s,4)==SQLITE_NULL ? nil:sqlite3_column_int64(s,4),created:try string(s,5),purpose:purpose,categoryID:category,classificationRevision:revision)
    }
    public func list(query:String="",offset:Int=0,limit:Int=100,purpose:String?=nil,categoryID:String?=nil)throws->[CredentialMetadata] {
        guard offset>=0,offset<=100_000,limit>0,limit<=200,query.utf8.count<=512,
              purpose==nil || CredentialPurpose.valid(purpose!),
              categoryID==nil || categoryID=="" || validCategoryID(categoryID!) else{throw VaultReadError.malformed}
        let db=try open();defer{sqlite3_close(db)}
        // An old vault has no classification table. It stays readable and
        // every credential is unclassified without rewriting historical rows.
        let exists=try tableExists(db,"credential_classifications")
        let selectMetadata=exists ? "COALESCE(c.purpose,'unclassified'),c.category_id,COALESCE(c.revision,0)" : "'unclassified',NULL,0"
        let purposeSQL=exists ? "COALESCE(c.purpose,'unclassified')" : "'unclassified'"
        let categorySQL=exists ? "COALESCE(c.category_id,'')" : "''"
        let join=exists ? "LEFT JOIN credential_classifications c ON c.namespace=v.namespace AND c.secret_key=v.secret_key" : ""
        let s=try statement(db,"""
        SELECT v.namespace,v.secret_key,v.version,v.kind,v.expires_at,v.created_at,\(selectMetadata)
        FROM credential_versions v JOIN (SELECT namespace,secret_key,MAX(version) version FROM credential_versions GROUP BY namespace,secret_key) newest
        ON v.namespace=newest.namespace AND v.secret_key=newest.secret_key AND v.version=newest.version
        \(join)
        WHERE instr(lower(v.namespace || '/' || v.secret_key),lower(?)) > 0
        AND (? IS NULL OR \(purposeSQL)=?) AND (? IS NULL OR \(categorySQL)=?)
        ORDER BY v.namespace,v.secret_key LIMIT ? OFFSET ?
        """)
        defer{sqlite3_finalize(s)};try bind(s,1,query);try bindOptional(s,2,purpose);try bindOptional(s,3,purpose)
        try bindOptional(s,4,categoryID);try bindOptional(s,5,categoryID)
        sqlite3_bind_int64(s,6,Int64(limit));sqlite3_bind_int64(s,7,Int64(offset));var rows:[CredentialMetadata]=[]
        while true {let step=sqlite3_step(s);if step==SQLITE_DONE{return rows};guard step==SQLITE_ROW else{throw VaultReadError.database};rows.append(try metadata(s,classified:true))}
    }
    private func keyMaterial() throws -> Data {
        let keyPath=directory.appendingPathComponent("vault.key");try check(keyPath)
        let fd=Darwin.open(keyPath.path,O_RDONLY|O_NOFOLLOW);guard fd>=0 else{throw VaultReadError.unsafePath}
        let fh=FileHandle(fileDescriptor:fd,closeOnDealloc:true);defer{try? fh.close()}
        let key=try fh.read(upToCount:33) ?? Data();guard key.count==32 else{throw VaultReadError.malformed};return key
    }
    private func associatedData(_ item:CredentialMetadata)throws ->Data {
        let parts:[Any]=["agent-hub-v1",item.namespace,item.name,item.version,item.kind,item.expires.map{$0 as Any} ?? NSNull(),item.created]
        return try JSONSerialization.data(withJSONObject:parts,options:[.withoutEscapingSlashes])
    }
    private func validCategoryID(_ id:String)->Bool {
        id.range(of:"^cat-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",options:.regularExpression) != nil
    }
    private func label(_ name:String)throws->String {
        let trimmed=name.trimmingCharacters(in:.whitespacesAndNewlines)
        guard !trimmed.isEmpty,trimmed.utf16.count<=40,!trimmed.unicodeScalars.contains(where:{$0.value<32 || $0.value==127}) else{throw VaultReadError.malformed}
        return trimmed
    }
    private func ensureClassification(_ db:OpaquePointer)throws {
        // Identical additive tables used by Python; legacy SDK operations
        // remain independent of these tables and preserve their contents.
        let schema="""
        CREATE TABLE IF NOT EXISTS credential_categories(id TEXT PRIMARY KEY,revision INTEGER NOT NULL CHECK(revision>0),ciphertext BLOB NOT NULL) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS credential_classifications(namespace TEXT NOT NULL,secret_key TEXT NOT NULL,revision INTEGER NOT NULL CHECK(revision>0),purpose TEXT NOT NULL,category_id TEXT,PRIMARY KEY(namespace,secret_key)) WITHOUT ROWID;
        CREATE INDEX IF NOT EXISTS credential_classification_filter ON credential_classifications(purpose,category_id);
        """
        guard sqlite3_exec(db,schema,nil,nil,nil)==SQLITE_OK else{throw VaultReadError.database}
    }
    private func blob(_ q:OpaquePointer,_ column:Int32,limit:Int=1_048_576)throws->Data {
        let n=sqlite3_column_bytes(q,column)
        guard n>=28,n<=limit,let raw=sqlite3_column_blob(q,column) else{throw VaultReadError.malformed}
        return Data(bytes:raw,count:Int(n))
    }
    private func bindBlob(_ q:OpaquePointer,_ column:Int32,_ data:Data)throws {
        let transient=unsafeBitCast(-1,to:sqlite3_destructor_type.self)
        guard data.withUnsafeBytes({sqlite3_bind_blob(q,column,$0.baseAddress,Int32(data.count),transient)})==SQLITE_OK else{throw VaultReadError.database}
    }
    private func aad(_ prefix:String,_ identity:String,_ revision:Int64)throws->Data {
        try JSONSerialization.data(withJSONObject:[prefix,identity,revision],options:[.withoutEscapingSlashes])
    }
    private func decryptMetadata(_ data:Data,prefix:String,identity:String,revision:Int64,key:Data)throws->Data {
        guard revision>0,revision<=9007199254740991 else{throw VaultReadError.malformed}
        return try AES.GCM.open(AES.GCM.SealedBox(combined:data),using:SymmetricKey(data:key),authenticating:aad(prefix,identity,revision))
    }
    private func encryptMetadata(_ data:Data,prefix:String,identity:String,revision:Int64,key:Data)throws->Data {
        guard let sealed=try AES.GCM.seal(data,using:SymmetricKey(data:key),authenticating:aad(prefix,identity,revision)).combined else{throw VaultReadError.malformed}
        return sealed
    }
    private func categories(_ db:OpaquePointer)throws->[CredentialCategory] {
        guard try tableExists(db,"credential_categories") else{return []}
        let q=try statement(db,"SELECT id,revision,ciphertext FROM credential_categories ORDER BY id LIMIT 2001");defer{sqlite3_finalize(q)}
        var key=try keyMaterial();defer{key.resetBytes(in:0..<key.count)}
        var rows:[CredentialCategory]=[]
        while true {
            let step=sqlite3_step(q);if step==SQLITE_DONE{break};guard step==SQLITE_ROW,rows.count<2000 else{throw VaultReadError.database}
            let id=try string(q,0),revision=sqlite3_column_int64(q,1)
            guard validCategoryID(id),let name=String(data:try decryptMetadata(blob(q,2),prefix:"agent-hub-credential-category-v1",identity:id,revision:revision,key:key),encoding:.utf8),
                  try label(name)==name else{throw VaultReadError.malformed}
            rows.append(CredentialCategory(id:id,name:name,revision:revision))
        }
        return rows.sorted{$0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending}
    }
    public func listCategories()throws->[CredentialCategory] {
        let db=try open();defer{sqlite3_close(db)};return try categories(db)
    }
    public func saveCategoryAfterOwnerAuthentication(name:String,category:CredentialCategory?=nil)throws->CredentialCategory {
        let name=try label(name),id=category?.id ?? "cat-"+UUID().uuidString.lowercased()
        guard validCategoryID(id) else{throw VaultReadError.malformed}
        let db=try open(readOnly:false);defer{sqlite3_close(db)}
        guard sqlite3_exec(db,"BEGIN IMMEDIATE",nil,nil,nil)==SQLITE_OK else{throw VaultReadError.database}
        var committed=false;defer{if !committed{sqlite3_exec(db,"ROLLBACK",nil,nil,nil)}}
        try ensureClassification(db)
        let catalog=try categories(db)
        let current=catalog.first{$0.id==id}
        guard current==category,(category != nil || catalog.count<2000),
              !catalog.contains(where:{$0.id != id && $0.name.localizedCaseInsensitiveCompare(name) == .orderedSame}) else{throw VaultReadError.changed}
        let revision=(current?.revision ?? 0)+1
        guard revision<=9007199254740991 else{throw VaultReadError.malformed}
        var key=try keyMaterial();defer{key.resetBytes(in:0..<key.count)}
        let ciphertext=try encryptMetadata(Data(name.utf8),prefix:"agent-hub-credential-category-v1",identity:id,revision:revision,key:key)
        let q=try statement(db,"INSERT INTO credential_categories VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET revision=excluded.revision,ciphertext=excluded.ciphertext")
        defer{sqlite3_finalize(q)};try bind(q,1,id);sqlite3_bind_int64(q,2,revision);try bindBlob(q,3,ciphertext)
        guard sqlite3_step(q)==SQLITE_DONE,sqlite3_exec(db,"COMMIT",nil,nil,nil)==SQLITE_OK else{throw VaultReadError.database}
        committed=true;return CredentialCategory(id:id,name:name,revision:revision)
    }
    public func classifyAfterOwnerAuthentication(_ item:CredentialMetadata,purpose:String,categoryID:String?)throws {
        guard CredentialPurpose.valid(purpose),categoryID==nil || validCategoryID(categoryID!) else{throw VaultReadError.malformed}
        let db=try open(readOnly:false);defer{sqlite3_close(db)}
        guard sqlite3_exec(db,"BEGIN IMMEDIATE",nil,nil,nil)==SQLITE_OK else{throw VaultReadError.database}
        var committed=false;defer{if !committed{sqlite3_exec(db,"ROLLBACK",nil,nil,nil)}}
        try ensureClassification(db)
        let current=try statement(db,"SELECT MAX(version) FROM credential_versions WHERE namespace=? AND secret_key=?");defer{sqlite3_finalize(current)}
        try bind(current,1,item.namespace);try bind(current,2,item.name)
        guard sqlite3_step(current)==SQLITE_ROW,sqlite3_column_int64(current,0)>0 else{throw VaultReadError.unavailable}
        let old=try statement(db,"SELECT revision FROM credential_classifications WHERE namespace=? AND secret_key=?");defer{sqlite3_finalize(old)}
        try bind(old,1,item.namespace);try bind(old,2,item.name)
        let code=sqlite3_step(old),revision=code==SQLITE_ROW ? sqlite3_column_int64(old,0):0
        guard [SQLITE_ROW,SQLITE_DONE].contains(code),revision==item.classificationRevision,revision<9007199254740991 else{throw VaultReadError.changed}
        if let categoryID {guard try categories(db).contains(where:{$0.id==categoryID}) else{throw VaultReadError.changed}}
        let q=try statement(db,"INSERT INTO credential_classifications VALUES(?,?,?,?,?) ON CONFLICT(namespace,secret_key) DO UPDATE SET revision=excluded.revision,purpose=excluded.purpose,category_id=excluded.category_id")
        defer{sqlite3_finalize(q)};try bind(q,1,item.namespace);try bind(q,2,item.name);sqlite3_bind_int64(q,3,revision+1)
        try bind(q,4,purpose);try bindOptional(q,5,categoryID)
        guard sqlite3_step(q)==SQLITE_DONE,sqlite3_exec(db,"COMMIT",nil,nil,nil)==SQLITE_OK else{throw VaultReadError.database}
        committed=true
    }
    private func validBrowserCategory(_ id:String)->Bool {
        ["website","software","server","database","platform","system"].contains(id) || validCategoryID(id)
    }
    private func browserCatalog(_ db:OpaquePointer,collection:String,revision:Int64,ciphertext:Data?)throws->([[String:Any]],[BrowserCategory]) {
        guard revision>0,let ciphertext else{return([],[])}
        var key=try keyMaterial();defer{key.resetBytes(in:0..<key.count)}
        let raw=try decryptMetadata(ciphertext,prefix:"agent-hub-browser-catalog-v1",identity:collection,revision:revision,key:key)
        guard let list=try JSONSerialization.jsonObject(with:raw) as? [[String:Any]],list.count<=2000 else{throw VaultReadError.malformed}
        var seen=Set<String>(),categories:[BrowserCategory]=[]
        for entry in list {
            guard let id=entry["id"] as? String,validBrowserCategory(id),seen.insert(id).inserted,
                  let name=entry["name"] as? String,try label(name)==name,
                  let updated=entry["updatedAt"] as? Int64,updated>=0,updated<=9007199254740991 else{throw VaultReadError.malformed}
            let retired=entry["deleted"] as? Bool ?? false
            guard Set(entry.keys)==Set(retired ? ["id","name","updatedAt","deleted"]:["id","name","updatedAt"]) else{throw VaultReadError.malformed}
            let q=try statement(db,"SELECT COUNT(*) FROM browser_record_categories WHERE collection_id=? AND category_id=?");defer{sqlite3_finalize(q)}
            try bind(q,1,collection);try bind(q,2,id);guard sqlite3_step(q)==SQLITE_ROW else{throw VaultReadError.database}
            var recordCount=sqlite3_column_int64(q,0)
            if id=="website" {
                let unclassified=try statement(db,"SELECT COUNT(*) FROM browser_records b WHERE b.collection_id=? AND NOT EXISTS(SELECT 1 FROM browser_record_categories m WHERE m.collection_id=b.collection_id AND m.id=b.id)")
                defer{sqlite3_finalize(unclassified)};try bind(unclassified,1,collection);guard sqlite3_step(unclassified)==SQLITE_ROW else{throw VaultReadError.database}
                recordCount+=sqlite3_column_int64(unclassified,0)
            }
            categories.append(BrowserCategory(id:id,name:name,updatedAt:updated,deleted:retired,recordCount:recordCount))
        }
        return (list,categories)
    }
    public func listBrowserCategoryCollections()throws->[BrowserCategoryCollection] {
        let db=try open();defer{sqlite3_close(db)}
        guard try tableExists(db,"browser_collections") else{return []}
        // Legacy collections remain visible as empty until the extension has
        // synchronized its catalog; no guessing of account identities.
        let exists=try tableExists(db,"browser_catalogs")
        let q=try statement(db,exists ? "SELECT c.id,m.revision,m.ciphertext FROM browser_collections c LEFT JOIN browser_catalogs m ON m.collection_id=c.id ORDER BY c.id LIMIT 1001":"SELECT id,NULL,NULL FROM browser_collections ORDER BY id LIMIT 1001")
        defer{sqlite3_finalize(q)}
        var result:[BrowserCategoryCollection]=[]
        while true {
            let step=sqlite3_step(q);if step==SQLITE_DONE{return result}
            guard step==SQLITE_ROW,result.count<1000 else{throw VaultReadError.database}
            let id=try string(q,0),revision=sqlite3_column_int64(q,1)
            let ciphertext=sqlite3_column_type(q,2)==SQLITE_NULL ? nil:try blob(q,2)
            let (_,categories)=try browserCatalog(db,collection:id,revision:revision,ciphertext:ciphertext)
            result.append(BrowserCategoryCollection(id:id,revision:revision,categories:categories))
        }
    }
    public func renameBrowserCategoryAfterOwnerAuthentication(collection:BrowserCategoryCollection,category:BrowserCategory,name:String)throws {
        let name=try label(name)
        guard !category.deleted,validBrowserCategory(category.id) else{throw VaultReadError.malformed}
        let db=try open(readOnly:false);defer{sqlite3_close(db)}
        guard sqlite3_exec(db,"BEGIN IMMEDIATE",nil,nil,nil)==SQLITE_OK else{throw VaultReadError.database}
        var committed=false;defer{if !committed{sqlite3_exec(db,"ROLLBACK",nil,nil,nil)}}
        let read=try statement(db,"SELECT revision,ciphertext FROM browser_catalogs WHERE collection_id=?");defer{sqlite3_finalize(read)}
        try bind(read,1,collection.id);guard sqlite3_step(read)==SQLITE_ROW,sqlite3_column_int64(read,0)==collection.revision,
            collection.revision<9007199254740991 else{throw VaultReadError.changed}
        let (raw,cat)=try browserCatalog(db,collection:collection.id,revision:collection.revision,ciphertext:blob(read,1))
        guard let index=cat.firstIndex(where:{$0.id==category.id && !$0.deleted && $0.updatedAt==category.updatedAt}),
              !cat.contains(where:{$0.id != category.id && !$0.deleted && $0.name.localizedCaseInsensitiveCompare(name) == .orderedSame}) else{throw VaultReadError.changed}
        var next=raw
        let updated=max(Int64(Date().timeIntervalSince1970*1000),category.updatedAt+1)
        guard updated<=9007199254740991 else{throw VaultReadError.malformed}
        next[index]["name"]=name;next[index]["updatedAt"]=updated
        let revision=collection.revision+1
        var key=try keyMaterial();defer{key.resetBytes(in:0..<key.count)}
        let ciphertext=try encryptMetadata(JSONSerialization.data(withJSONObject:next,options:[.withoutEscapingSlashes]),prefix:"agent-hub-browser-catalog-v1",identity:collection.id,revision:revision,key:key)
        let write=try statement(db,"UPDATE browser_catalogs SET revision=?,ciphertext=? WHERE collection_id=? AND revision=?")
        defer{sqlite3_finalize(write)};sqlite3_bind_int64(write,1,revision);try bindBlob(write,2,ciphertext);try bind(write,3,collection.id);sqlite3_bind_int64(write,4,collection.revision)
        guard sqlite3_step(write)==SQLITE_DONE,sqlite3_changes(db)==1 else{throw VaultReadError.changed}
        let generation=try statement(db,"UPDATE browser_collections SET generation=generation+1 WHERE id=?");defer{sqlite3_finalize(generation)};try bind(generation,1,collection.id)
        guard sqlite3_step(generation)==SQLITE_DONE,sqlite3_changes(db)==1,sqlite3_exec(db,"COMMIT",nil,nil,nil)==SQLITE_OK else{throw VaultReadError.database}
        committed=true
    }
    public func saveAfterOwnerAuthentication(namespace:String,name:String,value:Data,kind:String,expectedVersion:Int64,expires:Int64?) throws -> CredentialMetadata {
        let pattern="^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$"
        guard namespace.range(of:pattern,options:.regularExpression) != nil,name.range(of:pattern,options:.regularExpression) != nil, ["text","json","binary"].contains(kind),value.count<=8*1024*1024,expectedVersion>=0,expectedVersion<Int64.max else{throw VaultReadError.malformed}
        if kind != "binary" && String(data:value,encoding:.utf8)==nil {throw VaultReadError.malformed}
        if kind == "json" { _ = try JSONSerialization.jsonObject(with:value,options:[.fragmentsAllowed]) }
        if let expires,expires<=Int64(Date().timeIntervalSince1970){throw VaultReadError.expired}
        let db=try open(readOnly:false);defer{sqlite3_close(db)}
        guard sqlite3_exec(db,"BEGIN IMMEDIATE",nil,nil,nil)==SQLITE_OK else{throw VaultReadError.database};var committed=false;defer{if !committed{sqlite3_exec(db,"ROLLBACK",nil,nil,nil)}}
        let current=try statement(db,"SELECT MAX(version) FROM credential_versions WHERE namespace=? AND secret_key=?");defer{sqlite3_finalize(current)};try bind(current,1,namespace);try bind(current,2,name);guard sqlite3_step(current)==SQLITE_ROW,sqlite3_column_int64(current,0)==expectedVersion else{throw VaultReadError.changed}
        let formatter=ISO8601DateFormatter();formatter.formatOptions=[.withInternetDateTime]
        let item=CredentialMetadata(namespace:namespace,name:name,version:expectedVersion+1,kind:kind,expires:expires,created:formatter.string(from:Date()))
        var key=try keyMaterial();defer{key.resetBytes(in:0..<key.count)}
        guard let sealed=try AES.GCM.seal(value,using:SymmetricKey(data:key),authenticating:associatedData(item)).combined else{throw VaultReadError.malformed}
        let insert=try statement(db,"INSERT INTO credential_versions(namespace,secret_key,version,kind,expires_at,created_at,ciphertext) VALUES(?,?,?,?,?,?,?)");defer{sqlite3_finalize(insert)};try bind(insert,1,namespace);try bind(insert,2,name);sqlite3_bind_int64(insert,3,item.version);try bind(insert,4,kind);if let expires{sqlite3_bind_int64(insert,5,expires)}else{sqlite3_bind_null(insert,5)};try bind(insert,6,item.created)
        let transient=unsafeBitCast(-1,to:sqlite3_destructor_type.self);let bound=sealed.withUnsafeBytes{sqlite3_bind_blob(insert,7,$0.baseAddress,Int32(sealed.count),transient)};guard bound==SQLITE_OK,sqlite3_step(insert)==SQLITE_DONE else{throw VaultReadError.database}
        let audit=try statement(db,"INSERT INTO credential_audit(namespace,secret_key,version,action,occurred_at) VALUES(?,?,?,'put',?)");defer{sqlite3_finalize(audit)};try bind(audit,1,namespace);try bind(audit,2,name);sqlite3_bind_int64(audit,3,item.version);sqlite3_bind_int64(audit,4,Int64(Date().timeIntervalSince1970));guard sqlite3_step(audit)==SQLITE_DONE,sqlite3_exec(db,"COMMIT",nil,nil,nil)==SQLITE_OK else{throw VaultReadError.database};committed=true
        return item
    }
    public func readAfterOwnerAuthentication(_ selection:CredentialMetadata)throws->Data {
        let db=try open(readOnly:false);defer{sqlite3_close(db)}
        guard sqlite3_exec(db,"BEGIN IMMEDIATE",nil,nil,nil)==SQLITE_OK else{throw VaultReadError.database}
        var committed=false;defer{if !committed{sqlite3_exec(db,"ROLLBACK",nil,nil,nil)}}
        let s=try statement(db,"SELECT namespace,secret_key,version,kind,expires_at,created_at,ciphertext FROM credential_versions WHERE namespace=? AND secret_key=? ORDER BY version DESC LIMIT 1")
        defer{sqlite3_finalize(s)};try bind(s,1,selection.namespace);try bind(s,2,selection.name)
        guard sqlite3_step(s)==SQLITE_ROW else{throw VaultReadError.unavailable}
        let newest=try metadata(s);guard newest.namespace==selection.namespace,newest.name==selection.name,newest.version==selection.version,newest.kind==selection.kind,newest.expires==selection.expires,newest.created==selection.created else{throw VaultReadError.changed};guard !newest.isExpired else{throw VaultReadError.expired}
        let n=sqlite3_column_bytes(s,6);guard n>=28,n<=8*1024*1024+28,let blob=sqlite3_column_blob(s,6) else{throw VaultReadError.malformed}
        var key=try keyMaterial();defer{key.resetBytes(in:0..<key.count)}
        let aad=try associatedData(newest)
        let box=try AES.GCM.SealedBox(combined:Data(bytes:blob,count:Int(n)))
        var value=try AES.GCM.open(box,using:SymmetricKey(data:key),authenticating:aad)
        let audit=try statement(db,"INSERT INTO credential_audit(namespace,secret_key,version,action,occurred_at) VALUES(?,?,?,'get',?)")
        defer{sqlite3_finalize(audit)};try bind(audit,1,newest.namespace);try bind(audit,2,newest.name);sqlite3_bind_int64(audit,3,newest.version);sqlite3_bind_int64(audit,4,Int64(Date().timeIntervalSince1970))
        guard sqlite3_step(audit)==SQLITE_DONE,sqlite3_exec(db,"COMMIT",nil,nil,nil)==SQLITE_OK else{value.resetBytes(in:0..<value.count);throw VaultReadError.database};committed=true
        return value
    }
}
