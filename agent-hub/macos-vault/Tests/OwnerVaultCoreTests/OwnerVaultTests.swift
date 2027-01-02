import XCTest
import Foundation
import CryptoKit
import SQLite3
@testable import OwnerVaultCore

final class OwnerVaultTests: XCTestCase {
    func makeFixture() throws -> (URL,OwnerVault,Data) {
        let dir=FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString,isDirectory:true)
        try FileManager.default.createDirectory(at:dir,withIntermediateDirectories:false,attributes:[.posixPermissions:0o700])
        addTeardownBlock {try? FileManager.default.removeItem(at:dir)}
        let key=Data(repeating:7,count:32),value=Data("synthetic-fixture-owner-only".utf8)
        let keyPath=dir.appendingPathComponent("vault.key");try key.write(to:keyPath,options:.atomic);try FileManager.default.setAttributes([.posixPermissions:0o600],ofItemAtPath:keyPath.path)
        let dbPath=dir.appendingPathComponent("vault.sqlite3");FileManager.default.createFile(atPath:dbPath.path,contents:nil,attributes:[.posixPermissions:0o600]);var db:OpaquePointer?;XCTAssertEqual(sqlite3_open(dbPath.path,&db),SQLITE_OK);defer{sqlite3_close(db)}
        XCTAssertEqual(sqlite3_exec(db,"CREATE TABLE credential_versions(namespace TEXT,secret_key TEXT,version INTEGER,kind TEXT,expires_at INTEGER,created_at TEXT,ciphertext BLOB); CREATE TABLE credential_audit(namespace TEXT,secret_key TEXT,version INTEGER,action TEXT,occurred_at INTEGER);",nil,nil,nil),SQLITE_OK)
        let aad=Data("[\"agent-hub-v1\",\"fixture\",\"owner-test\",1,\"text\",null,\"2026-01-01T00:00:00Z\"]".utf8)
        let encrypted=try AES.GCM.seal(value,using:SymmetricKey(data:key),authenticating:aad).combined!
        let hex=encrypted.map{String(format:"%02x",$0)}.joined()
        XCTAssertEqual(sqlite3_exec(db,"INSERT INTO credential_versions VALUES('fixture','owner-test',1,'text',NULL,'2026-01-01T00:00:00Z',X'\(hex)')",nil,nil,nil),SQLITE_OK)
        return(dir,OwnerVault(directory:dir),value)
    }
    func testReadAndAudit() throws {
        let (dir,vault,value)=try makeFixture();let rows=try vault.list(query:"OWNER");XCTAssertEqual(rows.count,1);XCTAssertEqual(rows[0].id,"secret://fixture/owner-test")
        XCTAssertEqual(try vault.readAfterOwnerAuthentication(rows[0]),value)
        var db:OpaquePointer?;XCTAssertEqual(sqlite3_open_v2(dir.appendingPathComponent("vault.sqlite3").path,&db,SQLITE_OPEN_READONLY,nil),SQLITE_OK);defer{sqlite3_close(db)}
        var s:OpaquePointer?;XCTAssertEqual(sqlite3_prepare_v2(db,"SELECT COUNT(*) FROM credential_audit WHERE action='get'",-1,&s,nil),SQLITE_OK);defer{sqlite3_finalize(s)};XCTAssertEqual(sqlite3_step(s),SQLITE_ROW);XCTAssertEqual(sqlite3_column_int(s,0),1)
    }
    func testUnsafePermissionsAndMetadataTamper() throws {
        let (dir,vault,_)=try makeFixture();let rows=try vault.list();let key=dir.appendingPathComponent("vault.key")
        try FileManager.default.setAttributes([.posixPermissions:0o644],ofItemAtPath:key.path);XCTAssertThrowsError(try vault.readAfterOwnerAuthentication(rows[0]))
        try FileManager.default.setAttributes([.posixPermissions:0o600],ofItemAtPath:key.path)
        var db:OpaquePointer?;sqlite3_open(dir.appendingPathComponent("vault.sqlite3").path,&db);sqlite3_exec(db,"UPDATE credential_versions SET created_at='2026-01-02T00:00:00Z'",nil,nil,nil);sqlite3_close(db)
        XCTAssertThrowsError(try vault.readAfterOwnerAuthentication(rows[0]));XCTAssertThrowsError(try vault.readAfterOwnerAuthentication(vault.list()[0]))
    }
    func testVersionCASAndPythonInteroperability() throws {
        let (_,vault,value)=try makeFixture();let old=try vault.list()[0]
        let updated=try vault.saveAfterOwnerAuthentication(namespace:old.namespace,name:old.name,value:Data("rotated-synthetic".utf8),kind:"text",expectedVersion:old.version,expires:nil)
        XCTAssertEqual(updated.version,2);XCTAssertThrowsError(try vault.readAfterOwnerAuthentication(old));XCTAssertEqual(try vault.readAfterOwnerAuthentication(updated),Data("rotated-synthetic".utf8))
        XCTAssertThrowsError(try vault.saveAfterOwnerAuthentication(namespace:old.namespace,name:old.name,value:value,kind:"text",expectedVersion:old.version,expires:nil))
        let source=URL(fileURLWithPath:#filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("secure-vault/agent_hub")
        let python=URL(fileURLWithPath:"/opt/homebrew/bin/python3.11")
        if FileManager.default.isExecutableFile(atPath:python.path) {
            let p=Process();p.executableURL=python;p.arguments=["-B","-c","import sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from secure_vault import AgentVault; v=AgentVault(Path(sys.argv[2])); assert v.get('secret://fixture/owner-test')==b'rotated-synthetic'; v.close()",source.path,vault.directory.path];p.standardOutput=FileHandle.nullDevice;p.standardError=FileHandle.nullDevice;try p.run();p.waitUntilExit();XCTAssertEqual(p.terminationStatus,0)
        }
    }
    func testClassificationMigrationInteroperability() throws {
        let (dir,vault,value)=try makeFixture();let old=try vault.list()[0]
        XCTAssertEqual(old.purpose,"unclassified");XCTAssertEqual(try vault.listCategories().count,0)
        let cat=try vault.saveCategoryAfterOwnerAuthentication(name:"Synthetic classification")
        try vault.classifyAfterOwnerAuthentication(old,purpose:"api-key",categoryID:cat.id)
        XCTAssertThrowsError(try vault.classifyAfterOwnerAuthentication(old,purpose:"password",categoryID:cat.id))
        let row=try vault.list(purpose:"api-key",categoryID:cat.id)[0]
        XCTAssertEqual(row.kind,"text");XCTAssertEqual(try vault.readAfterOwnerAuthentication(row),value)
        XCTAssertTrue(try vault.list(purpose:"password").isEmpty)
        let renamed=try vault.saveCategoryAfterOwnerAuthentication(name:"Renamed synthetic",category:cat)
        XCTAssertEqual(renamed.id,cat.id);XCTAssertEqual(renamed.revision,2)
        XCTAssertThrowsError(try vault.saveCategoryAfterOwnerAuthentication(name:"Incorrect stale",category:cat))
        XCTAssertNil(try Data(contentsOf:dir.appendingPathComponent("vault.sqlite3")).range(of:Data("Renamed synthetic".utf8)))
        let source=URL(fileURLWithPath:#filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("secure-vault/agent_hub")
        let python=URL(fileURLWithPath:"/opt/homebrew/bin/python3.11")
        if FileManager.default.isExecutableFile(atPath:python.path) {
            let p=Process();p.executableURL=python;p.arguments=["-B","-c","import sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);from secure_vault import AgentVault;v=AgentVault(Path(sys.argv[2]));assert v.classification('secret://fixture/owner-test')['purpose']=='api-key';assert v.list_categories()[0]['name']=='Renamed synthetic';v.close()",source.path,vault.directory.path];p.standardOutput=FileHandle.nullDevice;p.standardError=FileHandle.nullDevice;try p.run();p.waitUntilExit();XCTAssertEqual(p.terminationStatus,0)
        }
    }
    func testClassificationPartialSaveRepairWithoutVersionIncrease() throws {
        let (dir,vault,_)=try makeFixture()
        let requestedCategory="cat-00000000-0000-4000-8000-000000000001"
        let payload=Data("synthetic-new-credential".utf8)
        // Exercise the exact post-auth sequence used by OwnerView.save, but
        // with a valid-looking category ID absent from this isolated database.
        let saved=try vault.saveAfterOwnerAuthentication(namespace:"fixture",name:"new-secret",value:payload,kind:"text",expectedVersion:0,expires:nil)
        var classificationFailed=false
        do {try vault.classifyAfterOwnerAuthentication(saved,purpose:"api-key",categoryID:requestedCategory)}
        catch {classificationFailed=true}
        XCTAssertTrue(classificationFailed)
        let pending=try XCTUnwrap(vault.list(query:saved.namespace+"/"+saved.name).first)
        XCTAssertEqual(pending.id,saved.id);XCTAssertEqual(pending.version,1)
        XCTAssertEqual(pending.purpose,"unclassified");XCTAssertNil(pending.categoryID)
        XCTAssertEqual(try vault.readAfterOwnerAuthentication(pending),payload)
        let replacement=try vault.saveCategoryAfterOwnerAuthentication(name:"Synthetic replacement")
        // Exercise OwnerView.classify (Edit Classification) independently of save.
        try vault.classifyAfterOwnerAuthentication(pending,purpose:"api-key",categoryID:replacement.id)
        let repaired=try XCTUnwrap(vault.list(query:saved.namespace+"/"+saved.name).first)
        XCTAssertEqual(repaired.version,1);XCTAssertEqual(repaired.classificationRevision,1)
        XCTAssertEqual(repaired.categoryID,replacement.id);XCTAssertEqual(repaired.purpose,"api-key")
        XCTAssertEqual(try vault.readAfterOwnerAuthentication(repaired),payload)
        var db:OpaquePointer?;XCTAssertEqual(sqlite3_open_v2(dir.appendingPathComponent("vault.sqlite3").path,&db,SQLITE_OPEN_READONLY,nil),SQLITE_OK);defer{sqlite3_close(db)}
        var stmt:OpaquePointer?;XCTAssertEqual(sqlite3_prepare_v2(db,"SELECT COUNT(*) FROM credential_versions WHERE namespace='fixture' AND secret_key='new-secret'",-1,&stmt,nil),SQLITE_OK);defer{sqlite3_finalize(stmt)}
        XCTAssertEqual(sqlite3_step(stmt),SQLITE_ROW);XCTAssertEqual(sqlite3_column_int(stmt,0),1)
    }
    func testIsolatedActualBrowserFixtureRename() throws {
        let env=ProcessInfo.processInfo.environment
        guard let path=env["SYNTHETIC_BROWSER_HUB_STATE"],let id=env["SYNTHETIC_BROWSER_CATEGORY"] else{throw XCTSkip("Opt-in synthetic dual-browser bridge fixture")}
        let dir=URL(fileURLWithPath:path).standardizedFileURL
        let scratch=dir.deletingLastPathComponent()
        guard dir.lastPathComponent=="hub",scratch.lastPathComponent.hasPrefix("vf-stable-dual-"),
            try String(contentsOf:scratch.appendingPathComponent("synthetic-fixture-marker"),encoding:.utf8)=="isolated-browser-test-only" else{throw XCTSkip("Synthetic fixture guard")}
        let vault=OwnerVault(directory:dir)
        let collection=try XCTUnwrap(vault.listBrowserCategoryCollections().first)
        let category=try XCTUnwrap(collection.categories.first{$0.id==id})
        XCTAssertEqual(category.recordCount,1)
        try vault.renameBrowserCategoryAfterOwnerAuthentication(collection:collection,category:category,name:"Synthetic renamed in SiYuan")
        let reloaded=try XCTUnwrap(vault.listBrowserCategoryCollections().first)
        let renamed=try XCTUnwrap(reloaded.categories.first{$0.id==id})
        XCTAssertEqual(renamed.name,"Synthetic renamed in SiYuan");XCTAssertEqual(renamed.recordCount,1)
        XCTAssertEqual(reloaded.revision,collection.revision+1)
        let website=try XCTUnwrap(reloaded.categories.first{$0.id=="website"})
        XCTAssertEqual(website.recordCount,1)
        try vault.renameBrowserCategoryAfterOwnerAuthentication(collection:reloaded,category:website,name:"Synthetic Website in SiYuan")
        let latest=try XCTUnwrap(vault.listBrowserCategoryCollections().first)
        XCTAssertEqual(latest.categories.first{$0.id=="website"}?.name,"Synthetic Website in SiYuan")
        XCTAssertEqual(latest.categories.first{$0.id=="website"}?.recordCount,1)
        XCTAssertEqual(latest.categories.first{$0.id==id}?.recordCount,1)
        XCTAssertEqual(latest.revision,collection.revision+2)

    }
    func testNewCredentialExpiryAndQuery() throws {
        let (_,vault,_)=try makeFixture();let future=Int64(Date().timeIntervalSince1970)+3600
        let item=try vault.saveAfterOwnerAuthentication(namespace:"fixture",name:"with-expiry",value:Data("{\"synthetic\":true}".utf8),kind:"json",expectedVersion:0,expires:future)
        XCTAssertEqual(item.expires,future);XCTAssertEqual(try vault.list(query:"with-expiry"),[item]);XCTAssertEqual(try vault.readAfterOwnerAuthentication(item),Data("{\"synthetic\":true}".utf8))
        XCTAssertThrowsError(try vault.saveAfterOwnerAuthentication(namespace:"fixture",name:"expired",value:Data("fixture".utf8),kind:"text",expectedVersion:0,expires:future-7200))
    }
}
