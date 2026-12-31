import SwiftUI
import LocalAuthentication
import AppKit
import OwnerVaultCore

@main struct OwnerVaultApp: App {
    var body: some Scene {
        WindowGroup("Agent Hub · 安全凭据") { OwnerView().frame(minWidth:760,minHeight:480) }
        .defaultSize(width:900,height:620)
    }
}

struct OwnerView: View {
    @State private var authorized=false
    @State private var rows:[CredentialMetadata]=[]
    @State private var selection:CredentialMetadata?
    @State private var query=""
    @State private var notice=""
    @State private var disclosed:String?
    @State private var generation=0
    @State private var offset=0
    @State private var hasMore=false
    @State private var authenticationInProgress=false
    @State private var editor:VaultEditRequest?
    @Environment(\.scenePhase) private var scenePhase
    private let vault:OwnerVault
    init(vault:OwnerVault=OwnerVault()){self.vault=vault}
    #if DEBUG
    // Off-screen test-only fixture. No command-line switch or release auth bypass.
    init(fixtureVault:OwnerVault, fixtureRows:[CredentialMetadata], selected:CredentialMetadata?){
        vault=fixtureVault
        _authorized=State(initialValue:true)
        _rows=State(initialValue:fixtureRows)
        _selection=State(initialValue:selected)
    }
    #endif
    var body: some View {
        Group {
            if !authorized { locked }
            else {
                HStack(spacing:0) {
                    VStack(alignment:.leading,spacing:0) {
                        HStack {
                            Text("凭据").font(.title2.weight(.semibold))
                            Spacer()
                            Button {conceal();editor=VaultEditRequest(item:nil)} label: {
                                Image(systemName:"plus").font(.system(size:16,weight:.semibold))
                            }.buttonStyle(.borderless).help("新增凭据").accessibilityLabel("新增凭据")
                        }.padding(.horizontal,16).padding(.top,20).padding(.bottom,12)
                        HStack(spacing:6) {
                            Image(systemName:"magnifyingglass").foregroundStyle(.secondary)
                            TextField("搜索项目或凭据名称",text:$query).textFieldStyle(.plain)
                            if !query.isEmpty {Button {query=""} label:{Image(systemName:"xmark.circle.fill")}.buttonStyle(.borderless).accessibilityLabel("清除搜索")}
                        }.padding(9).background(.quaternary,in:RoundedRectangle(cornerRadius:9))
                            .padding(.horizontal,14).onChange(of:query) { _ in load(reset:true) }
                        ScrollView {
                            VStack(spacing:5) {
                                ForEach(rows) { item in
                                    Button {
                                        selection=item
                                    } label: {
                                        HStack(spacing:10) {
                                            Image(systemName:item.kind == "binary" ? "lock.doc" : "key.horizontal")
                                                .foregroundStyle(selection == item ? Color.accentColor : Color.secondary)
                                            VStack(alignment:.leading,spacing:4) {
                                                Text(item.name).font(.body.weight(.medium)).lineLimit(1)
                                                Text(item.namespace).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                                            }
                                            Spacer(minLength:0)
                                            if item.isExpired { Image(systemName:"clock.badge.exclamationmark").foregroundStyle(.orange).accessibilityLabel("已过期") }
                                        }.padding(.vertical,10).padding(.horizontal,12)
                                            .frame(maxWidth:.infinity,alignment:.leading)
                                            .background(selection == item ? Color.accentColor.opacity(0.14) : Color.clear,
                                                in:RoundedRectangle(cornerRadius:9))
                                            .contentShape(Rectangle())
                                    }.buttonStyle(.plain)
                                        .accessibilityElement(children:.combine)
                                        .accessibilityAddTraits(selection == item ? .isSelected : [])
                                }
                                if hasMore { Button("加载更多") {load(reset:false)}.padding() }
                                if rows.isEmpty { Text("暂无凭据").font(.callout).foregroundStyle(.secondary).padding() }
                            }.padding(.vertical,12).padding(.horizontal,10)
                        }
                        Divider().padding(.horizontal,12)
                        Button {lock()} label:{Label("锁定凭据库",systemImage:"lock").frame(maxWidth:.infinity,alignment:.leading)}
                            .buttonStyle(.borderless).padding(16)
                    }.frame(width:250).frame(maxHeight:.infinity)
                        .background(Color(nsColor:.controlBackgroundColor))
                    Divider()
                    Group {
                        if let selection { detail(selection) }
                        else {
                            VStack(spacing:12) {
                                Image(systemName:"lock.shield").font(.system(size:44,weight:.light)).foregroundStyle(.secondary)
                                Text("选择一项凭据").font(.title2.weight(.semibold))
                                Text("仅在授权查看时解密，不进入普通知识库或 Agent 上下文。").font(.callout).foregroundStyle(.secondary)
                            }.padding().frame(maxWidth:.infinity,maxHeight:.infinity)
                        }
                    }.frame(maxWidth:.infinity,maxHeight:.infinity)
                }
            }
        }.background(Color(nsColor:.windowBackgroundColor)).sheet(item:$editor) { request in
            CredentialEditor(request:request) { namespace,name,value,kind,expiry in
                editor=nil;save(namespace:namespace,name:name,value:value,kind:kind,expected:request.item?.version ?? 0,expiry:expiry)
            }
        }.onChange(of:selection) { _ in conceal() }.onChange(of:scenePhase) { phase in if phase != .active && !authenticationInProgress { conceal() } }
    }
    private var locked:some View {
        VStack(spacing:18) {
            Image(systemName:"lock.shield.fill").font(.system(size:54,weight:.light)).foregroundStyle(Color.accentColor)
            Text("你的安全凭据库").font(.largeTitle.weight(.semibold))
            Text("使用本机身份验证后查看。凭据始终独立于思源文档。") .foregroundStyle(.secondary)
            Button("解锁凭据库") { authenticate("解锁 Agent Hub 安全凭据库") { authorized=true;load(reset:true) } }.buttonStyle(.borderedProminent).controlSize(.large)
            if !notice.isEmpty { Text(notice).font(.callout).foregroundStyle(.secondary) }
        }.frame(maxWidth:.infinity,maxHeight:.infinity)
    }
    private func detail(_ item:CredentialMetadata)->some View {
        ScrollView { VStack(alignment:.leading,spacing:20) {
            HStack(alignment:.center,spacing:12) { Image(systemName:"key.horizontal.fill").font(.system(size:28,weight:.medium)).foregroundStyle(Color.accentColor);VStack(alignment:.leading,spacing:4) {Text(item.name).font(.title.weight(.semibold));Text(item.namespace).foregroundStyle(.secondary)};Spacer();Text(item.isExpired ? "已过期":"有效").font(.caption.weight(.semibold)).padding(.horizontal,10).padding(.vertical,6).background(.quaternary,in:Capsule()) }
            GroupBox("凭据信息") { VStack(alignment:.leading,spacing:14) {
                LabeledContent("引用",value:item.id).textSelection(.enabled)
                LabeledContent("当前版本",value:"\(item.version)")
                LabeledContent("类型",value:item.kind)
                LabeledContent("有效期",value:item.expires.map { Date(timeIntervalSince1970:TimeInterval($0)).formatted() } ?? "未设置")
            }.padding(8).frame(maxWidth:.infinity,alignment:.leading) }
            GroupBox("受保护的内容") { VStack(alignment:.leading,spacing:16) {
                Text(disclosed ?? "••••••••••••••••").font(.system(.body,design:.monospaced)).textSelection(.disabled).frame(maxWidth:.infinity,alignment:.leading)
                HStack { if item.kind != "binary" { Button(disclosed == nil ? "验证后查看":"隐藏") { if disclosed != nil {conceal()} else {reveal(item,copyOnly:false)} }.buttonStyle(.borderedProminent); Button("验证后复制") {reveal(item,copyOnly:true)}.buttonStyle(.bordered) };Button("更新凭据") {conceal();editor=VaultEditRequest(item:item)}.buttonStyle(.bordered);Spacer() }
                Text("每次查看或复制都需要本机身份验证；离开窗口、切换条目或 30 秒后隐藏。复制后 30 秒清理剪贴板（若未被其他内容覆盖）。").font(.caption).foregroundStyle(.secondary)
            }.padding(8) }
            if !notice.isEmpty {Text(notice).font(.callout).foregroundStyle(.secondary)}
            Spacer()
        }.padding(28) }
    }
    private func load(reset:Bool) {
        if reset {offset=0;rows=[];selection=nil;conceal()}
        do {let loaded=try vault.list(query:query,offset:offset,limit:100);rows += loaded;offset += loaded.count;hasMore=loaded.count==100;notice=""}
        catch {notice="无法读取安全凭据库，请检查本机服务。";hasMore=false}
    }
    private func lock(){conceal();editor=nil;rows=[];selection=nil;authorized=false;notice=""}
    private func conceal(){generation+=1;disclosed=nil}
    private func authenticate(_ reason:String,success:@escaping @MainActor ()->Void) {
        guard !authenticationInProgress else{return}
        let context=LAContext();var error:NSError?
        guard context.canEvaluatePolicy(.deviceOwnerAuthentication,error:&error) else{notice="此设备暂时无法进行身份验证。";return}
        authenticationInProgress=true
        context.evaluatePolicy(.deviceOwnerAuthentication,localizedReason:reason) { valid,_ in Task { @MainActor in authenticationInProgress=false;if valid {success()} else {notice="身份验证未完成，未读取凭据。"} } }
    }
    private func save(namespace:String,name:String,value:String,kind:String,expected:Int64,expiry:Int64?) {
        conceal();let ticket=generation
        authenticate(expected==0 ? "授权新增凭据":"授权更新此凭据") {
            guard ticket==generation,authorized else{return}
            do { var data=Data(value.utf8);defer{data.resetBytes(in:0..<data.count)}
                let saved=try vault.saveAfterOwnerAuthentication(namespace:namespace,name:name,value:data,kind:kind,expectedVersion:expected,expires:expiry)
                query=saved.namespace+"/"+saved.name;load(reset:true);selection=rows.first{$0.id==saved.id};notice="已保存新版本。"
            } catch {notice="未能保存。请检查名称、有效期或重新读取最新版本。"}
        }
    }
    private func reveal(_ item:CredentialMetadata,copyOnly:Bool) {
        conceal();let ticket=generation
        authenticate(copyOnly ? "复制此凭据":"查看此凭据") {
            guard ticket==generation,authorized,selection==item,scenePhase == .active else{return}
            do {var bytes=try vault.readAfterOwnerAuthentication(item);defer{bytes.resetBytes(in:0..<bytes.count)};guard let value=String(data:bytes,encoding:.utf8) else{notice="此凭据为二进制内容。";return}
                if copyOnly {let pb=NSPasteboard.general;pb.clearContents();pb.setString(value,forType:.string);let change=pb.changeCount;notice="已复制（30 秒后自动清理）";DispatchQueue.main.asyncAfter(deadline:.now()+30){if pb.changeCount==change{pb.clearContents()}}}
                else {disclosed=value;DispatchQueue.main.asyncAfter(deadline:.now()+30){if generation==ticket{conceal()}}}
            } catch {notice="凭据已过期、发生变化或无法读取；请刷新列表。"}
        }
    }
}

struct VaultEditRequest: Identifiable { let id=UUID();let item:CredentialMetadata? }
struct CredentialEditor: View {
    let request:VaultEditRequest
    let onSave:(String,String,String,String,Int64?)->Void
    @Environment(\.dismiss) private var dismiss
    @State private var namespace:String
    @State private var name:String
    @State private var kind:String
    @State private var secret=""
    @State private var usesExpiry:Bool
    @State private var expiry:Date
    init(request:VaultEditRequest,onSave:@escaping(String,String,String,String,Int64?)->Void) {
        self.request=request;self.onSave=onSave;_namespace=State(initialValue:request.item?.namespace ?? "");_name=State(initialValue:request.item?.name ?? "");_kind=State(initialValue:request.item?.kind == "json" ? "json":"text");_usesExpiry=State(initialValue:request.item?.expires != nil);_expiry=State(initialValue:request.item?.expires.map {Date(timeIntervalSince1970:TimeInterval($0))} ?? Date().addingTimeInterval(86400*30))
    }
    var body:some View {
        VStack(alignment:.leading,spacing:18) {
            Text(request.item == nil ? "新增凭据":"更新凭据").font(.title2.weight(.semibold))
            Text("只在本机加密保管；保存前验证身份。更新保留全部历史版本。") .foregroundStyle(.secondary).font(.callout)
            Form {
                TextField("项目命名空间",text:$namespace).disabled(request.item != nil)
                TextField("凭据名称",text:$name).disabled(request.item != nil)
                Picker("类型",selection:$kind) {Text("文本 / 密码").tag("text");Text("JSON").tag("json")}
                SecureField("输入新的凭据内容（不显示旧值）",text:$secret)
                Toggle("设定有效期",isOn:$usesExpiry)
                if usesExpiry {DatePicker("到期时间",selection:$expiry,in:Date()...)}
            }.formStyle(.grouped)
            HStack { Button("取消"){secret="";dismiss()};Spacer();Button("验证并保存") {
                    let value=secret;secret="";onSave(namespace,name,value,kind,usesExpiry ? Int64(expiry.timeIntervalSince1970):nil)
                }.buttonStyle(.borderedProminent).disabled(namespace.isEmpty||name.isEmpty||secret.isEmpty||(usesExpiry&&expiry<=Date())||request.item?.kind=="binary") }
            if request.item?.kind=="binary" {Text("二进制凭据请通过受保护的本机文件注入入口更新。") .font(.caption).foregroundStyle(.secondary)}
        }.padding(22).frame(width:490)
    }
}
