import SwiftUI
import LocalAuthentication
import AppKit
import OwnerVaultCore

@main struct OwnerVaultApp: App {
    var body: some Scene {
        WindowGroup("Agent Hub · 安全凭据") { OwnerView().frame(minWidth:720,minHeight:460) }
        .defaultSize(width:940,height:650)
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
    @State private var metadataEditor:MetadataEditRequest?
    @State private var categories:[CredentialCategory]=[]
    @State private var browserCollections:[BrowserCategoryCollection]=[]
    @State private var selectedCollection:String?
    @State private var section="agent"
    @State private var purposeFilter="*"
    @State private var categoryFilter="*"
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
                            VStack(alignment:.leading,spacing:4) {
                                Text("安全凭据").font(.title2.weight(.semibold))
                                Text("Agent Hub").font(.caption).foregroundStyle(.secondary)
                            }
                            Spacer()
                            if section=="agent" {
                                Button {conceal();editor=VaultEditRequest(item:nil)} label: {
                                    Image(systemName:"plus").font(.system(size:16,weight:.semibold))
                                }.buttonStyle(.bordered).controlSize(.regular).help("新增凭据").accessibilityLabel("新增凭据")
                            }
                        }.padding(.horizontal,18).padding(.top,24).padding(.bottom,16)
                        Picker("凭据来源",selection:$section) {
                            Text("Agent 密钥").tag("agent")
                            Text("VaultFill").tag("browser")
                        }.pickerStyle(.segmented).labelsHidden().padding(.horizontal,14).padding(.bottom,12)
                            .onChange(of:section) { _ in conceal();selection=nil;refreshMetadata() }
                        if section=="agent" {
                        HStack(spacing:6) {
                            Image(systemName:"magnifyingglass").foregroundStyle(.secondary)
                            TextField("搜索凭据或项目",text:$query).textFieldStyle(.plain).accessibilityLabel("搜索项目或凭据名称")
                            if !query.isEmpty {Button {query=""} label:{Image(systemName:"xmark.circle.fill")}.buttonStyle(.borderless).accessibilityLabel("清除搜索")}
                        }.padding(10).background(.quaternary,in:RoundedRectangle(cornerRadius:10))
                            .padding(.horizontal,14).onChange(of:query) { _ in load(reset:true) }
                        VStack(spacing:8) {
                            Picker("用途",selection:$purposeFilter) {
                                Text("全部用途").tag("*")
                                ForEach(CredentialPurpose.options,id:\.id) { type in Text(type.title).tag(type.id) }
                            }.onChange(of:purposeFilter) { _ in load(reset:true) }
                            HStack {
                                Picker("分类",selection:$categoryFilter) {
                                    Text("全部分类").tag("*")
                                    Text("未分组").tag("")
                                    ForEach(categories) { category in Text(category.name).tag(category.id) }
                                }.onChange(of:categoryFilter) { _ in load(reset:true) }
                                Button {conceal();metadataEditor = .category} label:{Image(systemName:"folder.badge.plus")}
                                    .buttonStyle(.borderless).help("管理分类").accessibilityLabel("管理分类")
                            }
                        }.padding(.horizontal,14).padding(.top,12)
                        ScrollView {
                            LazyVStack(spacing:4) {
                                ForEach(rows) { item in
                                    Button {
                                        selection=item
                                    } label: {
                                        HStack(spacing:10) {
                                            Image(systemName:item.kind == "binary" ? "lock.doc" : "key.horizontal")
                                                .font(.system(size:14,weight:.semibold))
                                                .foregroundStyle(selection == item ? Color.accentColor : Color.secondary)
                                                .frame(width:32,height:32)
                                                .background(.quaternary,in:RoundedRectangle(cornerRadius:8))
                                            VStack(alignment:.leading,spacing:4) {
                                                Text(item.name).font(.body.weight(.medium)).lineLimit(1)
                                                Text(item.namespace+" · "+CredentialPurpose.label(item.purpose))
                                                    .font(.caption).foregroundStyle(.secondary).lineLimit(1)
                                            }
                                            Spacer(minLength:0)
                                            if item.isExpired { Image(systemName:"clock.badge.exclamationmark").foregroundStyle(.orange).accessibilityLabel("已过期") }
                                        }.padding(.vertical,7).padding(.horizontal,10)
                                            .frame(maxWidth:.infinity,alignment:.leading)
                                            .background(selection == item ? Color.accentColor.opacity(0.14) : Color.clear,
                                                in:RoundedRectangle(cornerRadius:9))
                                            .contentShape(Rectangle())
                                    }.buttonStyle(.plain)
                                        .accessibilityElement(children:.combine)
                                        .accessibilityAddTraits(selection == item ? .isSelected : [])
                                }
                                if hasMore { Button("加载更多") {load(reset:false)}.padding() }
                                if rows.isEmpty {
                                    VStack(spacing:8) {
                                        Image(systemName:query.isEmpty ? "archivebox" : "magnifyingglass").font(.title2)
                                        Text(query.isEmpty ? "暂无凭据" : "未找到匹配的凭据").font(.callout)
                                    }.foregroundStyle(.secondary).padding(20).frame(maxWidth:.infinity)
                                }
                            }.padding(.vertical,12).padding(.horizontal,10)
                        }
                        } else {
                            HStack {
                                Text("浏览器集合").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                                Spacer()
                                Button {refreshMetadata()} label:{Image(systemName:"arrow.clockwise")}.buttonStyle(.borderless)
                                    .accessibilityLabel("刷新浏览器分类")
                            }.padding(.horizontal,18).padding(.vertical,12)
                            ScrollView {
                                LazyVStack(spacing:6) {
                                    ForEach(Array(browserCollections.enumerated()),id:\.element.id) { index,collection in
                                        Button {
                                            conceal();selectedCollection=collection.id
                                        } label:{
                                            HStack(spacing:10) {
                                                Image(systemName:"folder.fill").foregroundStyle(Color.accentColor)
                                                VStack(alignment:.leading,spacing:4) {
                                                    Text("集合 "+String(index+1)).font(.body.weight(.medium))
                                                    Text(String(collection.id.prefix(8))+" · "+String(collection.categories.filter{!$0.deleted}.count)+" 个分类")
                                                        .font(.caption).foregroundStyle(.secondary)
                                                }
                                                Spacer()
                                            }.padding(10).frame(maxWidth:.infinity,alignment:.leading)
                                                .background(selectedCollection==collection.id ? Color.accentColor.opacity(0.14):Color.clear,
                                                    in:RoundedRectangle(cornerRadius:9))
                                        }.buttonStyle(.plain)
                                    }
                                    if browserCollections.isEmpty {Text("尚未连接 VaultFill").font(.callout).foregroundStyle(.secondary).padding(16)}
                                }.padding(.horizontal,12)
                            }
                        }
                        Divider().padding(.horizontal,12)
                        Button {lock()} label:{Label("锁定凭据库",systemImage:"lock.fill").frame(maxWidth:.infinity,alignment:.center)}
                            .buttonStyle(.bordered).controlSize(.large).padding(16)
                    }.frame(width:258).frame(maxHeight:.infinity)
                        .background(.regularMaterial)
                    Divider()
                    Group {
                        if section=="browser" {
                            browserDetail
                        } else if let selection { detail(selection) }
                        else {
                            VStack(spacing:12) {
                                Image(systemName:"lock.shield").font(.system(size:36,weight:.regular))
                                    .foregroundStyle(Color.accentColor).frame(width:78,height:78)
                                    .background(Color.accentColor.opacity(0.10),in:RoundedRectangle(cornerRadius:22))
                                Text("选择一项凭据").font(.title2.weight(.semibold))
                                Text("仅在授权查看时解密，不进入普通知识库或 Agent 上下文。").font(.callout).foregroundStyle(.secondary)
                            }.padding().frame(maxWidth:.infinity,maxHeight:.infinity)
                        }
                    }.frame(maxWidth:.infinity,maxHeight:.infinity)
                }
            }
        }.background(Color(nsColor:.windowBackgroundColor)).sheet(item:$editor) { request in
            CredentialEditor(request:request,categories:categories) { namespace,name,value,kind,expiry,purpose,category in
                editor=nil;save(namespace:namespace,name:name,value:value,kind:kind,expected:request.item?.version ?? 0,expiry:expiry,purpose:purpose,category:category)
            }
        }.sheet(item:$metadataEditor) { request in
            switch request {
            case .classification(let item):
                ClassificationEditor(item:item,categories:categories) { purpose,category in
                    metadataEditor=nil;classify(item,purpose:purpose,category:category)
                }
            case .category:
                AgentCategoryEditor(categories:categories) { name,category in
                    metadataEditor=nil;saveCategory(name,category:category)
                }
            case .browser(let collection,let category):
                BrowserCategoryEditor(category:category) { name in
                    metadataEditor=nil;renameBrowserCategory(collection,category:category,name:name)
                }
            }
        }.onChange(of:selection) { _ in conceal() }.onChange(of:scenePhase) { phase in if phase != .active && !authenticationInProgress { conceal() } }
    }
    private var locked:some View {
        VStack(spacing:18) {
            Image(systemName:"lock.shield.fill").font(.system(size:46,weight:.medium))
                .foregroundStyle(Color.accentColor).frame(width:104,height:104)
                .background(Color.accentColor.opacity(0.12),in:RoundedRectangle(cornerRadius:29))
                .accessibilityHidden(true)
            Text("你的安全凭据库").font(.largeTitle.weight(.semibold))
            Text("使用本机身份验证后查看。凭据始终独立于思源文档。").foregroundStyle(.secondary).multilineTextAlignment(.center).frame(maxWidth:420)
            Button { authenticate("解锁 Agent Hub 安全凭据库") { authorized=true;refreshMetadata();load(reset:true) } } label:{
                Label("解锁凭据库",systemImage:"lock.open").frame(minWidth:150)
            }.buttonStyle(.borderedProminent).controlSize(.large).disabled(authenticationInProgress)
            if !notice.isEmpty { Text(notice).font(.callout).foregroundStyle(.secondary) }
        }.frame(maxWidth:.infinity,maxHeight:.infinity)
    }
    private func detail(_ item:CredentialMetadata)->some View {
        ScrollView { VStack(alignment:.leading,spacing:20) {
            HStack(alignment:.center,spacing:14) {
                Image(systemName:"key.horizontal.fill").font(.system(size:26,weight:.medium))
                    .foregroundStyle(Color.accentColor).frame(width:58,height:58)
                    .background(Color.accentColor.opacity(0.10),in:RoundedRectangle(cornerRadius:16))
                VStack(alignment:.leading,spacing:4) {
                    Text(item.name).font(.title.weight(.semibold)).lineLimit(2)
                    Text(item.namespace).foregroundStyle(.secondary).lineLimit(2)
                }
                Spacer(minLength:0)
                Label(item.isExpired ? "已过期":"有效",systemImage:item.isExpired ? "clock.badge.exclamationmark":"checkmark.circle.fill")
                    .font(.caption.weight(.semibold)).padding(.horizontal,10).padding(.vertical,6)
                    .background(.quaternary,in:Capsule())
            }
            GroupBox("凭据信息") { VStack(alignment:.leading,spacing:14) {
                LabeledContent("引用",value:item.id).textSelection(.enabled)
                LabeledContent("当前版本",value:"\(item.version)")
                LabeledContent("存储格式",value:item.kind)
                LabeledContent("用途类型",value:CredentialPurpose.label(item.purpose))
                LabeledContent("分类",value:categories.first{$0.id==item.categoryID}?.name ?? "未分组")
                Button {conceal();metadataEditor = .classification(item)} label:{Label("编辑用途与分类",systemImage:"tag")}
                    .buttonStyle(.bordered).disabled(authenticationInProgress)
                LabeledContent("有效期",value:item.expires.map { Date(timeIntervalSince1970:TimeInterval($0)).formatted() } ?? "未设置")
            }.padding(8).frame(maxWidth:.infinity,alignment:.leading) }
            GroupBox("受保护的内容") { VStack(alignment:.leading,spacing:16) {
                Text(disclosed ?? "••••••••••••••••").font(.system(.body,design:.monospaced)).textSelection(.disabled).frame(maxWidth:.infinity,alignment:.leading)
                ViewThatFits(in:.horizontal) {
                    HStack(spacing:10) { protectedActions(item); Spacer(minLength:0) }
                    VStack(alignment:.leading,spacing:10) { protectedActions(item) }
                }.controlSize(.large).disabled(authenticationInProgress)
                Text("每次查看或复制都需要本机身份验证；离开窗口、切换条目或 30 秒后隐藏。复制后 30 秒清理剪贴板（若未被其他内容覆盖）。").font(.caption).foregroundStyle(.secondary)
            }.padding(8) }
            if !notice.isEmpty {Text(notice).font(.callout).foregroundStyle(.secondary)}
            Spacer()
        }.padding(28) }
    }
    @ViewBuilder private func protectedActions(_ item:CredentialMetadata)->some View {
        if item.kind != "binary" {
            Button {
                if disclosed != nil {conceal()} else {reveal(item,copyOnly:false)}
            } label: {
                Label(disclosed == nil ? "验证后查看":"隐藏",systemImage:disclosed == nil ? "eye":"eye.slash")
            }.buttonStyle(.borderedProminent)
            Button {reveal(item,copyOnly:true)} label: {Label("验证后复制",systemImage:"doc.on.doc")}
                .buttonStyle(.bordered)
        }
        Button {conceal();editor=VaultEditRequest(item:item)} label: {Label("更新凭据",systemImage:"pencil")}
            .buttonStyle(.bordered)
    }
    private var browserDetail:some View {
        ScrollView {
            VStack(alignment:.leading,spacing:18) {
                Label("VaultFill 分类",systemImage:"folder.fill").font(.title.weight(.semibold))
                Text("分类目录与已经授权的网站登录归属单独同步。不同集合不会合并；归档分类不会删除凭据。")
                    .font(.callout).foregroundStyle(.secondary)
                if let collection=browserCollections.first(where:{$0.id==selectedCollection}) {
                    HStack {
                        Label("集合 "+String(collection.id.prefix(8)),systemImage:"link")
                            .font(.headline)
                        Spacer()
                        Text("版本 "+String(collection.revision)).font(.caption).foregroundStyle(.secondary)
                    }
                    if collection.categories.isEmpty {
                        Text("等待 VaultFill 新版本同步分类目录。").font(.callout).foregroundStyle(.secondary)
                    }
                    ForEach(collection.categories) { category in
                        HStack(spacing:12) {
                            Image(systemName:category.deleted ? "archivebox":"folder").foregroundStyle(.secondary)
                                .frame(width:28)
                            VStack(alignment:.leading,spacing:4) {
                                Text(category.name).font(.body.weight(.medium))
                                Text(String(category.recordCount)+" 条已授权记录"+(category.deleted ? " · 已归档":""))
                                    .font(.caption).foregroundStyle(.secondary)
                            }
                            Spacer()
                            if !category.deleted {
                                Button {conceal();metadataEditor = .browser(collection,category)} label:{Label("重命名",systemImage:"pencil")}
                                    .buttonStyle(.bordered).disabled(authenticationInProgress)
                            }
                        }.padding(12).background(.quaternary,in:RoundedRectangle(cornerRadius:11))
                    }
                } else {
                    Text("选择一个已连接的浏览器集合").font(.callout).foregroundStyle(.secondary)
                }
                if !notice.isEmpty {Text(notice).font(.callout).foregroundStyle(.secondary)}
            }.padding(28).frame(maxWidth:.infinity,alignment:.leading)
        }
    }
    private func refreshMetadata() {
        do {
            categories=try vault.listCategories()
            browserCollections=try vault.listBrowserCategoryCollections()
            if !browserCollections.contains(where:{$0.id==selectedCollection}) {selectedCollection=browserCollections.first?.id}
        } catch {notice="分类读取失败，请刷新后重试。"}
    }
    private func classify(_ item:CredentialMetadata,purpose:String,category:String?) {
        conceal();let ticket=generation
        authenticate("更新凭据用途和分类") {
            guard ticket==generation,authorized else{return}
            do {
                try vault.classifyAfterOwnerAuthentication(item,purpose:purpose,categoryID:category)
                refreshMetadata();load(reset:true);selection=rows.first{$0.id==item.id};notice="分类已更新。"
            } catch {notice="分类未更新，请重新读取最新版本。"}
        }
    }
    private func saveCategory(_ name:String,category:CredentialCategory?) {
        conceal();let ticket=generation
        authenticate("保存凭据分类") {
            guard ticket==generation,authorized else{return}
            do {_=try vault.saveCategoryAfterOwnerAuthentication(name:name,category:category);refreshMetadata();notice="分类已保存。"}
            catch {notice="分类保存失败，可能同名或已变化。"}
        }
    }
    private func renameBrowserCategory(_ collection:BrowserCategoryCollection,category:BrowserCategory,name:String) {
        conceal();let ticket=generation
        authenticate("重命名 VaultFill 分类") {
            guard ticket==generation,authorized else{return}
            do {try vault.renameBrowserCategoryAfterOwnerAuthentication(collection:collection,category:category,name:name);refreshMetadata();notice="分类名称将在下一次 VaultFill 同步中更新。"}
            catch {notice="分类已变化或同名，刷新后重试。"}
        }
    }
    private func load(reset:Bool) {
        if reset {offset=0;rows=[];selection=nil;conceal()}
        do {let loaded=try vault.list(query:query,offset:offset,limit:100,purpose:purposeFilter=="*" ? nil:purposeFilter,categoryID:categoryFilter=="*" ? nil:categoryFilter);rows += loaded;offset += loaded.count;hasMore=loaded.count==100;notice=""}
        catch {notice="无法读取安全凭据库，请检查本机服务。";hasMore=false}
    }
    private func lock(){conceal();editor=nil;metadataEditor=nil;rows=[];selection=nil;categories=[];browserCollections=[];selectedCollection=nil;purposeFilter="*";categoryFilter="*";query="";section="agent";authorized=false;notice=""}
    private func conceal(){generation+=1;disclosed=nil}
    private func authenticate(_ reason:String,success:@escaping @MainActor ()->Void) {
        guard !authenticationInProgress else{return}
        let context=LAContext();var error:NSError?
        guard context.canEvaluatePolicy(.deviceOwnerAuthentication,error:&error) else{notice="此设备暂时无法进行身份验证。";return}
        authenticationInProgress=true
        context.evaluatePolicy(.deviceOwnerAuthentication,localizedReason:reason) { valid,_ in Task { @MainActor in authenticationInProgress=false;if valid {success()} else {notice="身份验证未完成，未读取凭据。"} } }
    }
    private func save(namespace:String,name:String,value:String,kind:String,expected:Int64,expiry:Int64?,purpose:String,category:String?) {
        conceal();let ticket=generation
        authenticate(expected==0 ? "授权新增凭据":"授权更新此凭据") {
            guard ticket==generation,authorized else{return}
            do { var data=Data(value.utf8);defer{data.resetBytes(in:0..<data.count)}
                let saved=try vault.saveAfterOwnerAuthentication(namespace:namespace,name:name,value:data,kind:kind,expectedVersion:expected,expires:expiry)
                var classificationFailed=false
                if expected==0 && (purpose != "unclassified" || category != nil) {
                    do {try vault.classifyAfterOwnerAuthentication(saved,purpose:purpose,categoryID:category)}
                    catch {classificationFailed=true}
                }
                purposeFilter="*";categoryFilter="*";query=saved.namespace+"/"+saved.name;load(reset:true);selection=rows.first{$0.id==saved.id}
                notice=classificationFailed ? "凭据已保存，分类未保存，请编辑分类后重试。":"已保存新版本。"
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
    let categories:[CredentialCategory]
    let onSave:(String,String,String,String,Int64?,String,String?)->Void
    @Environment(\.dismiss) private var dismiss
    @State private var namespace:String
    @State private var name:String
    @State private var kind:String
    @State private var secret=""
    @State private var usesExpiry:Bool
    @State private var expiry:Date
    @State private var purpose="unclassified"
    @State private var category=""
    init(request:VaultEditRequest,categories:[CredentialCategory],onSave:@escaping(String,String,String,String,Int64?,String,String?)->Void) {
        self.request=request;self.categories=categories;self.onSave=onSave;_namespace=State(initialValue:request.item?.namespace ?? "");_name=State(initialValue:request.item?.name ?? "");_kind=State(initialValue:request.item?.kind == "json" ? "json":"text");_usesExpiry=State(initialValue:request.item?.expires != nil);_expiry=State(initialValue:request.item?.expires.map {Date(timeIntervalSince1970:TimeInterval($0))} ?? Date().addingTimeInterval(86400*30))
    }
    var body:some View {
        VStack(alignment:.leading,spacing:18) {
            Text(request.item == nil ? "新增凭据":"更新凭据").font(.title2.weight(.semibold))
            Text("只在本机加密保管；保存前验证身份。更新保留全部历史版本。") .foregroundStyle(.secondary).font(.callout)
            Form {
                TextField("项目命名空间",text:$namespace).disabled(request.item != nil)
                TextField("凭据名称",text:$name).disabled(request.item != nil)
                Picker("存储格式",selection:$kind) {Text("文本 / 密码").tag("text");Text("JSON").tag("json")}
                if request.item==nil {
                    Picker("用途类型",selection:$purpose) {ForEach(CredentialPurpose.options,id:\.id){type in Text(type.title).tag(type.id)}}
                    Picker("分类",selection:$category) {Text("未分组").tag("");ForEach(categories){entry in Text(entry.name).tag(entry.id)}}
                }
                SecureField("输入新的凭据内容（不显示旧值）",text:$secret)
                Toggle("设定有效期",isOn:$usesExpiry)
                if usesExpiry {DatePicker("到期时间",selection:$expiry,in:Date()...)}
            }.formStyle(.grouped)
            HStack { Button("取消"){secret="";dismiss()};Spacer();Button("验证并保存") {
                    let value=secret;secret="";onSave(namespace,name,value,kind,usesExpiry ? Int64(expiry.timeIntervalSince1970):nil,purpose,category.isEmpty ? nil:category)
                }.buttonStyle(.borderedProminent).disabled(namespace.isEmpty||name.isEmpty||secret.isEmpty||(usesExpiry&&expiry<=Date())||request.item?.kind=="binary") }
            if request.item?.kind=="binary" {Text("二进制凭据请通过受保护的本机文件注入入口更新。") .font(.caption).foregroundStyle(.secondary)}
        }.padding(22).frame(width:490)
    }
}

enum MetadataEditRequest: Identifiable {
    case classification(CredentialMetadata),category,browser(BrowserCategoryCollection,BrowserCategory)
    var id:String {
        switch self {
        case .classification(let item):return item.id
        case .category:return "category-manager"
        case .browser(let collection,let category):return collection.id+"/"+category.id
        }
    }
}

struct ClassificationEditor:View {
    let item:CredentialMetadata
    let categories:[CredentialCategory]
    let onSave:(String,String?)->Void
    @Environment(\.dismiss) private var dismiss
    @State private var purpose:String
    @State private var category:String
    init(item:CredentialMetadata,categories:[CredentialCategory],onSave:@escaping(String,String?)->Void) {
        self.item=item;self.categories=categories;self.onSave=onSave
        _purpose=State(initialValue:item.purpose);_category=State(initialValue:item.categoryID ?? "")
    }
    var body:some View {
        VStack(alignment:.leading,spacing:18) {
            Text("编辑凭据分类").font(.title2.weight(.semibold))
            Text(item.name).font(.callout).foregroundStyle(.secondary)
            Form {
                Picker("用途类型",selection:$purpose) {ForEach(CredentialPurpose.options,id:\.id){type in Text(type.title).tag(type.id)}}
                Picker("分类",selection:$category) {Text("未分组").tag("");ForEach(categories){entry in Text(entry.name).tag(entry.id)}}
            }.formStyle(.grouped)
            Text("仅更新分类元数据，凭据内容、引用和历史版本不变。").font(.caption).foregroundStyle(.secondary)
            HStack {Button("取消"){dismiss()};Spacer();Button("验证并保存"){onSave(purpose,category.isEmpty ? nil:category)}.buttonStyle(.borderedProminent)}
        }.padding(22).frame(width:450)
    }
}
struct AgentCategoryEditor:View {
    let categories:[CredentialCategory]
    let onSave:(String,CredentialCategory?)->Void
    @Environment(\.dismiss) private var dismiss
    @State private var selected=""
    @State private var name=""
    var body:some View {
        VStack(alignment:.leading,spacing:18) {
            Text("管理凭据分类").font(.title2.weight(.semibold))
            Form {
                Picker("选择分类",selection:$selected) {Text("新建分类").tag("");ForEach(categories){category in Text(category.name).tag(category.id)}}
                    .onChange(of:selected){id in name=categories.first{$0.id==id}?.name ?? ""}
                TextField("分类名称",text:$name)
            }.formStyle(.grouped)
            Text("支持新建与重命名。不删除或改写凭据。").font(.caption).foregroundStyle(.secondary)
            HStack {Button("取消"){dismiss()};Spacer();Button("验证并保存"){onSave(name,categories.first{$0.id==selected})}
                .buttonStyle(.borderedProminent).disabled(name.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty || name.utf16.count>40)}
        }.padding(22).frame(width:450)
    }
}
struct BrowserCategoryEditor:View {
    let category:BrowserCategory
    let onSave:(String)->Void
    @Environment(\.dismiss) private var dismiss
    @State private var name:String
    init(category:BrowserCategory,onSave:@escaping(String)->Void) {
        self.category=category;self.onSave=onSave;_name=State(initialValue:category.name)
    }
    var body:some View {
        VStack(alignment:.leading,spacing:18) {
            Text("重命名 VaultFill 分类").font(.title2.weight(.semibold))
            TextField("分类名称",text:$name).textFieldStyle(.roundedBorder)
            Text("分类稳定标识、归属和凭据内容不变；已连接同一集合的 VaultFill 下一次同步后更新名称。")
                .foregroundStyle(.secondary).font(.callout)
            HStack {Button("取消"){dismiss()};Spacer();Button("验证并保存"){onSave(name)}.buttonStyle(.borderedProminent)
                .disabled(name.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty || name.utf16.count>40)}
        }.padding(22).frame(width:450)
    }
}
