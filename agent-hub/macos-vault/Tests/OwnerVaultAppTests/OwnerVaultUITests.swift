#if DEBUG
import XCTest
import SwiftUI
import AppKit
import SQLite3
@testable import OwnerVaultApp
import OwnerVaultCore

final class OwnerVaultUITests:XCTestCase {
    @MainActor func testSyntheticLockedAndMetadataViewsOffscreen() async throws {
        // Actual encrypted fixture and actual OwnerVault adapter. No auth prompt,
        // clipboard, real vault, foreground window or browser profile.
        _ = NSApplication.shared
        let scratch=FileManager.default.temporaryDirectory.appendingPathComponent("owner-ui-synthetic-"+UUID().uuidString,isDirectory:true)
        try FileManager.default.createDirectory(at:scratch,withIntermediateDirectories:false,attributes:[.posixPermissions:0o700])
        defer {try? FileManager.default.removeItem(at:scratch)}
        let dir=scratch.appendingPathComponent("hub")
        let source=URL(fileURLWithPath:#filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("secure-vault/agent_hub")
        let python=URL(fileURLWithPath:"/opt/homebrew/bin/python3.11")
        guard FileManager.default.isExecutableFile(atPath:python.path) else {throw XCTSkip("Synthetic vault generator requires Python")}
        let script="""
        import sys
        from pathlib import Path
        import uuid,hashlib
        sys.path.insert(0,sys.argv[1])
        from secure_vault import AgentVault
        from vaultfill_host import BrowserBridge,PROTOCOL
        v=AgentVault(Path(sys.argv[2]),create=True)
        try:
            c=v.save_category('开发工具')
            v.put('secret://demo-personal/synthetic-api',b'SYNTHETIC-SECRET-NEVER-ON-SCREEN',purpose='api-key',category=c['id'])
            v.put('secret://demo-company/synthetic-service',b'{"fixture":true}',kind='json',purpose='service-account')
            v.put('secret://demo-personal/synthetic-login',b'SYNTHETIC-PASSWORD-NEVER-ON-SCREEN',purpose='password')
            h=BrowserBridge(v)
            origin='chrome-extension://'+'a'*32+'/'
            def req(op,**kw):return dict(protocol=PROTOCOL,op=op,**kw)
            for i in range(2):
                group,code=h.create_pair_code()
                pair=h.handle(req('pair',pair_code=code,vault_id=str(uuid.uuid4()),account_scope=hashlib.sha256(uuid.uuid4().bytes).hexdigest()),origin)
                assert pair['ok']
                auth={k:pair[k] for k in ('binding_id','token','vault_id','account_scope')}
                assert h.handle(req('metadata-init',**auth,collection_scope=hashlib.sha256(uuid.uuid4().bytes).hexdigest()),origin)['ok']
                entries=[dict(id='website',name='网站登录',updatedAt=1),dict(id='cat-00000000-0000-4000-8000-000000000001',name='常用工具',updatedAt=2)]
                assert h.handle(req('catalog-put',**auth,expected_revision=0,categories=entries),origin)['ok']
                login=dict(id='synthetic-id',name='Example',username='fixture',password='SYNTHETIC-BROWSER-NEVER-ON-SCREEN',uris=[dict(uri='https://example.test/login',match=1)])
                assert h.handle(req('put',**auth,id=login['id'],expected_revision=0,login=login),origin)['ok']
        finally:v.close()
        """
        let process=Process()
        process.executableURL=python;process.arguments=["-B","-c",script,source.path,dir.path]
        process.standardOutput=FileHandle.nullDevice;process.standardError=FileHandle.nullDevice
        try process.run();process.waitUntilExit()
        XCTAssertEqual(process.terminationStatus,0)
        let fixture=OwnerVault(directory:dir)
        let rows=try fixture.list()
        let categories=try fixture.listCategories()
        let groups=try fixture.listBrowserCategoryCollections()
        XCTAssertEqual(rows.count,3);XCTAssertEqual(categories.count,1);XCTAssertEqual(groups.count,2)
        XCTAssertEqual(groups.first?.categories.first?.recordCount,1)
        XCTAssertNil(try Data(contentsOf:dir.appendingPathComponent("vault.sqlite3")).range(of:Data("SYNTHETIC-SECRET-NEVER-ON-SCREEN".utf8)))
        let selected=try XCTUnwrap(rows.first{$0.name=="synthetic-api"})
        let output=ProcessInfo.processInfo.environment["AGENT_HUB_OWNER_UI_QA"].map{URL(fileURLWithPath:$0,isDirectory:true)}
        if let output {try FileManager.default.createDirectory(at:output,withIntermediateDirectories:true)}
        let standard=NSSize(width:980,height:650),compact=NSSize(width:720,height:460)
        func render<V:View>(_ view:V,name:String,appearance:NSAppearance.Name,size:NSSize=NSSize(width:980,height:650))throws -> String {
            let window=NSWindow(contentRect:NSRect(origin:.zero,size:size),styleMask:[.titled,.closable],backing:.buffered,defer:true)
            window.isReleasedWhenClosed=false
            window.appearance=NSAppearance(named:appearance)
            let host=NSHostingView(rootView:view.frame(width:size.width,height:size.height))
            host.frame=NSRect(origin:.zero,size:size)
            window.contentView=host
            host.layoutSubtreeIfNeeded()
            RunLoop.main.run(until:Date().addingTimeInterval(0.15))
            host.layoutSubtreeIfNeeded()
            XCTAssertFalse(window.isVisible)
            let bitmap=try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in:host.bounds))
            host.cacheDisplay(in:host.bounds,to:bitmap)
            let png=try XCTUnwrap(bitmap.representation(using:.png,properties:[:]))
            XCTAssertGreaterThan(png.count,5000,"render should contain more than a blank single-color image")
            if let output {try png.write(to:output.appendingPathComponent(name+".png"))}
            // Query only this hidden NSHostingView accessibility tree.
            var seen=Set<ObjectIdentifier>(),strings=[String]()
            func walk(_ obj:NSObject,depth:Int) {
                guard depth<35,seen.insert(ObjectIdentifier(obj)).inserted else{return}
                for attribute in ["accessibilityLabel","accessibilityTitle","accessibilityValue","accessibilityIdentifier"] {
                    let selector=NSSelectorFromString(attribute)
                    if obj.responds(to:selector),let value=obj.perform(selector)?.takeUnretainedValue() as? String {strings.append(value)}
                }
                let selector=NSSelectorFromString("accessibilityChildren")
                if obj.responds(to:selector),let children=obj.perform(selector)?.takeUnretainedValue() as? [NSObject] {
                    for child in children {walk(child,depth:depth+1)}
                }
            }
            walk(host,depth:0)
            let tree=strings.joined(separator:"\n")
            XCTAssertFalse(tree.contains("SYNTHETIC-SECRET-NEVER-ON-SCREEN"))
            XCTAssertFalse(tree.contains("SYNTHETIC-BROWSER-NEVER-ON-SCREEN"))
            if let output {try tree.write(to:output.appendingPathComponent(name+".ax.txt"),atomically:true,encoding:.utf8)}
            window.close()
            return tree
        }
        func view(_ advanced:Bool=false,_ section:String="agent")->OwnerView {
            OwnerView(fixtureVault:fixture,fixtureRows:rows,selected:selected,fixtureCategories:categories,fixtureBrowserCollections:groups,fixtureSection:section,fixtureAdvanced:advanced)
        }
        _=try render(OwnerView(vault:fixture),name:"owner-locked-light",appearance:.aqua,size:standard)
        let main=try render(view(),name:"owner-metadata-light",appearance:.aqua,size:standard)
        _=try render(view(),name:"owner-metadata-dark",appearance:.darkAqua,size:standard)
        let narrow=try render(view(),name:"owner-metadata-narrow",appearance:.aqua,size:compact)
        let advanced=try render(view(true),name:"owner-advanced",appearance:.aqua,size:standard)
        let browser=try render(view(false,"browser"),name:"owner-browser-light",appearance:.aqua,size:standard)
        _=try render(view(false,"browser"),name:"owner-browser-dark-narrow",appearance:.darkAqua,size:compact)
        // Some macOS versions expose an off-screen AX tree only after hosting
        // accessibility starts; assert semantics where the OS provides the tree,
        // and always keep the actual rendered image as verification.
        XCTAssertFalse(main.contains(selected.id));XCTAssertFalse(narrow.contains(selected.id))
        if main.contains("搜索密钥或项目") { XCTAssertTrue(main.contains("验证后查看密钥"));XCTAssertTrue(main.contains("验证后复制密钥"));XCTAssertTrue(main.contains("编辑分类")) }
        if advanced.contains("高级信息") {XCTAssertTrue(advanced.contains(selected.id))}
        if browser.contains("浏览器组 1") {XCTAssertTrue(browser.contains("重命名 网站登录"))}
    }
}
#endif
