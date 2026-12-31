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
    public var id: String { "secret://\(namespace)/\(name)" }
    public var isExpired: Bool { expires.map { $0 <= Int64(Date().timeIntervalSince1970) } ?? false }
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
    private func metadata(_ s:OpaquePointer)throws->CredentialMetadata {
        let ns=try string(s,0),name=try string(s,1)
        let allowed=CharacterSet(charactersIn:"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.")
        guard !ns.isEmpty,!name.isEmpty,ns.count<=96,name.count<=96,ns.unicodeScalars.allSatisfy(allowed.contains),name.unicodeScalars.allSatisfy(allowed.contains) else{throw VaultReadError.malformed}
        let kind=try string(s,3),version=sqlite3_column_int64(s,2);guard ["text","json","binary"].contains(kind),version>0 else{throw VaultReadError.malformed}
        return CredentialMetadata(namespace:ns,name:name,version:version,kind:kind,expires:sqlite3_column_type(s,4)==SQLITE_NULL ? nil:sqlite3_column_int64(s,4),created:try string(s,5))
    }
    public func list(query:String="",offset:Int=0,limit:Int=100)throws->[CredentialMetadata] {
        guard offset>=0,offset<=100_000,limit>0,limit<=200,query.utf8.count<=512 else{throw VaultReadError.malformed}
        let db=try open();defer{sqlite3_close(db)}
        let s=try statement(db,"""
        SELECT v.namespace,v.secret_key,v.version,v.kind,v.expires_at,v.created_at
        FROM credential_versions v JOIN (SELECT namespace,secret_key,MAX(version) version FROM credential_versions GROUP BY namespace,secret_key) newest
        ON v.namespace=newest.namespace AND v.secret_key=newest.secret_key AND v.version=newest.version
        WHERE instr(lower(v.namespace || '/' || v.secret_key),lower(?)) > 0
        ORDER BY v.namespace,v.secret_key LIMIT ? OFFSET ?
        """)
        defer{sqlite3_finalize(s)};try bind(s,1,query);sqlite3_bind_int64(s,2,Int64(limit));sqlite3_bind_int64(s,3,Int64(offset));var rows:[CredentialMetadata]=[]
        while true {let step=sqlite3_step(s);if step==SQLITE_DONE{return rows};guard step==SQLITE_ROW else{throw VaultReadError.database};rows.append(try metadata(s))}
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
        let newest=try metadata(s);guard newest==selection else{throw VaultReadError.changed};guard !newest.isExpired else{throw VaultReadError.expired}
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
