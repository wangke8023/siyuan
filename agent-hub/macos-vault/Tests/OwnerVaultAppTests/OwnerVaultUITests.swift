#if DEBUG
import XCTest
import SwiftUI
import AppKit
import SQLite3
@testable import OwnerVaultApp
import OwnerVaultCore

final class OwnerVaultUITests:XCTestCase {
    @MainActor func testSyntheticLockedAndMetadataViewsOffscreen() async throws {
        // No auth prompt, clipboard, actual owner vault, open/activate window.
        _ = NSApplication.shared
        let dir=FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString,isDirectory:true)
        try FileManager.default.createDirectory(at:dir,withIntermediateDirectories:false,attributes:[.posixPermissions:0o700])
        defer {try? FileManager.default.removeItem(at:dir)}
        let file=dir.appendingPathComponent("vault.sqlite3")
        XCTAssertTrue(FileManager.default.createFile(atPath:file.path,contents:nil,attributes:[.posixPermissions:0o600]))
        var db:OpaquePointer?
        XCTAssertEqual(sqlite3_open(file.path,&db),SQLITE_OK)
        XCTAssertEqual(sqlite3_exec(db,"CREATE TABLE credential_versions(namespace TEXT,secret_key TEXT,version INTEGER,kind TEXT,expires_at INTEGER,created_at TEXT,ciphertext BLOB); INSERT INTO credential_versions VALUES('demo-personal','synthetic-api',2,'text',NULL,'2026-01-01T00:00:00Z',X'00'),('demo-company','synthetic-service',1,'json',NULL,'2026-01-01T00:00:00Z',X'00')",nil,nil,nil),SQLITE_OK)
        sqlite3_close(db)
        let fixture=OwnerVault(directory:dir)
        let rows=try fixture.list()
        XCTAssertEqual(rows.count,2)
        let output=ProcessInfo.processInfo.environment["AGENT_HUB_OWNER_UI_QA"].map{URL(fileURLWithPath:$0,isDirectory:true)}
        if let output {try FileManager.default.createDirectory(at:output,withIntermediateDirectories:true)}
        let size=NSSize(width:900,height:620)
        func render<V:View>(_ view:V,name:String,appearance:NSAppearance.Name)throws {
            let window=NSWindow(contentRect:NSRect(origin:.zero,size:size),styleMask:[.titled,.closable],backing:.buffered,defer:true)
            window.isReleasedWhenClosed=false
            window.appearance=NSAppearance(named:appearance)
            let host=NSHostingView(rootView:view.frame(width:size.width,height:size.height))
            host.frame=NSRect(origin:.zero,size:size)
            window.contentView=host
            // A SwiftUI layout pass can be asynchronous; service only the local
            // test run loop, never present or activate this window.
            host.layoutSubtreeIfNeeded()
            RunLoop.main.run(until:Date().addingTimeInterval(0.15))
            host.layoutSubtreeIfNeeded()
            XCTAssertFalse(window.isVisible)
            let bitmap=try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in:host.bounds))
            host.cacheDisplay(in:host.bounds,to:bitmap)
            let png=try XCTUnwrap(bitmap.representation(using:.png,properties:[:]))
            XCTAssertGreaterThan(png.count,5000,"render should contain more than a blank single-color image")
            if let output {try png.write(to:output.appendingPathComponent(name))}
            window.close()
        }
        try render(OwnerView(vault:fixture),name:"owner-locked-light.png",appearance:.aqua)
        try render(OwnerView(fixtureVault:fixture,fixtureRows:rows,selected:rows.first),name:"owner-metadata-light.png",appearance:.aqua)
        try render(OwnerView(fixtureVault:fixture,fixtureRows:rows,selected:rows.first),name:"owner-metadata-dark.png",appearance:.darkAqua)
    }
}
#endif
