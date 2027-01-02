import SwiftUI
import LocalAuthentication
import AppKit
import OwnerVaultCore

@main struct OwnerVaultApp: App {
    var body: some Scene {
        WindowGroup("密码与密钥") { OwnerView().frame(minWidth:720,minHeight:460) }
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
    @FocusState private var searchFocused:Bool
    @State private var advancedDetails=false
    @Environment(\.scenePhase) private var scenePhase
    private let vault:OwnerVault
    init(vault:OwnerVault=OwnerVault()){self.vault=vault}
    #if DEBUG
    // Off-screen test-only fixture. No command-line switch or release auth bypass.
    init(fixtureVault:OwnerVault, fixtureRows:[CredentialMetadata], selected:CredentialMetadata?, fixtureCategories:[CredentialCategory]=[], fixtureBrowserCollections:[BrowserCategoryCollection]=[], fixtureSection:String="agent", fixtureAdvanced:Bool=false){
        vault=fixtureVault
        _authorized=State(initialValue:true)
        _rows=State(initialValue:fixtureRows)
        _selection=State(initialValue:selected)
        _categories=State(initialValue:fixtureCategories)
        _browserCollections=State(initialValue:fixtureBrowserCollections)
        _selectedCollection=State(initialValue:fixtureBrowserCollections.first?.id)
        _section=State(initialValue:fixtureSection)
        _advancedDetails=State(initialValue:fixtureAdvanced)
    }
    #endif
    var body: some View {
        Group {
            if !authorized { locked }
            else {
                GeometryReader { geometry in
                    HStack(spacing:0) {
                        let compact = geometry.size.width < 820
                        if !compact {
                            navigation.frame(width:174).frame(maxHeight:.infinity)
                                .background(.regularMaterial)
                            Divider()
                        }
                        listPane(compact:compact)
                            .frame(width:compact ? 248 : 264)
                            .frame(maxHeight:.infinity)
                        Divider()
                        Group {
                            if section=="browser" { browserDetail }
                            else if let selection { detail(selection).id(selection.id) }
                            else { emptyDetail }
                        }.frame(maxWidth:.infinity,maxHeight:.infinity)
                    }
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
        }.onChange(of:selection) { _ in conceal();advancedDetails=false }.onChange(of:scenePhase) { phase in if phase != .active && !authenticationInProgress { conceal() } }
    }
    private func navigate(_ destination:String) {
        guard section != destination else{return}
        conceal();selection=nil;section=destination;advancedDetails=false
        refreshMetadata()
        if destination=="agent" {load(reset:true)}
    }
    private var filtered:Bool { purposeFilter != "*" || categoryFilter != "*" }
    private var listTitle:String {
        if categoryFilter != "*" {return categories.first{$0.id==categoryFilter}?.name ?? "未分组"}
        if purposeFilter != "*" {return CredentialPurpose.label(purposeFilter)}
        return "全部密钥"
    }
    private func navRow(_ title:String,icon:String,selected:Bool,action:@escaping()->Void)->some View {
        Button(action:action) {
            Label {
                Text(title).font(.body.weight(selected ? .semibold : .regular)).lineLimit(1)
            } icon:{Image(systemName:icon).foregroundStyle(selected ? Color.accentColor : Color.secondary).frame(width:19)}
            .frame(maxWidth:.infinity,alignment:.leading).padding(.vertical,8).padding(.horizontal,10)
            .background(selected ? Color.accentColor.opacity(0.13) : Color.clear,in:RoundedRectangle(cornerRadius:7))
            .contentShape(Rectangle())
        }.buttonStyle(.plain).accessibilityAddTraits(selected ? .isSelected : [])
    }
    private var navigation:some View {
        VStack(alignment:.leading,spacing:0) {
            Text("密码与密钥").font(.title3.weight(.semibold)).padding(.horizontal,14).padding(.top,22).padding(.bottom,18)
                .accessibilityAddTraits(.isHeader)
            navRow("我的密钥",icon:"key.fill",selected:section=="agent") {navigate("agent")}
                .keyboardShortcut("1",modifiers:.command)
            navRow("浏览器分类",icon:"globe",selected:section=="browser") {navigate("browser")}
                .keyboardShortcut("2",modifiers:.command)
            if section=="agent" {
                Text("我的分组").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                    .padding(.horizontal,10).padding(.top,24).padding(.bottom,5)
                    .accessibilityAddTraits(.isHeader)
                ScrollView {
                    VStack(spacing:1) {
                        navRow("全部",icon:"tray",selected:categoryFilter=="*") {categoryFilter="*"}
                        navRow("未分组",icon:"folder",selected:categoryFilter=="") {categoryFilter=""}
                        ForEach(categories) { category in
                            navRow(category.name,icon:"folder",selected:categoryFilter==category.id) {categoryFilter=category.id}
                        }
                    }
                }
                Button {conceal();metadataEditor = .category} label:{Label("管理分组",systemImage:"folder.badge.plus")}
                    .buttonStyle(.borderless).foregroundStyle(.secondary).padding(.horizontal,10).padding(.vertical,10)
            } else { Spacer() }
            Divider().padding(.vertical,5)
            Button {lock()} label:{Label("锁定",systemImage:"lock.fill").frame(maxWidth:.infinity,alignment:.leading)}
                .buttonStyle(.borderless).padding(.horizontal,10).padding(.vertical,11)
                .keyboardShortcut("l",modifiers:.command).accessibilityLabel("锁定密码与密钥")
        }.padding(.horizontal,9).padding(.bottom,8)
    }
    private func listPane(compact:Bool)->some View {
        VStack(alignment:.leading,spacing:0) {
            if compact {
                HStack {
                    Picker("查看",selection:Binding(get:{section},set:{navigate($0)})) {
                        Text("我的密钥").tag("agent");Text("浏览器分类").tag("browser")
                    }.pickerStyle(.segmented).labelsHidden()
                    Button {lock()} label:{Image(systemName:"lock.fill")}.buttonStyle(.borderless)
                        .help("锁定").accessibilityLabel("锁定密码与密钥").keyboardShortcut("l",modifiers:.command)
                }.padding(.horizontal,12).padding(.top,13)
            }
            HStack(alignment:.center,spacing:8) {
                Text(section=="agent" ? listTitle : "已连接的浏览器")
                    .font(.title3.weight(.semibold)).lineLimit(1).accessibilityAddTraits(.isHeader)
                Spacer(minLength:0)
                if section=="agent" {
                    Button {conceal();editor=VaultEditRequest(item:nil)} label:{
                        Image(systemName:"plus").font(.system(size:15,weight:.semibold)).frame(width:20,height:20)
                    }.buttonStyle(.borderless).help("新增密钥").accessibilityLabel("新增密钥")
                        .keyboardShortcut("n",modifiers:.command).disabled(authenticationInProgress)
                } else {
                    Button {refreshMetadata()} label:{Image(systemName:"arrow.clockwise")}
                        .buttonStyle(.borderless).help("刷新浏览器分类").accessibilityLabel("刷新浏览器分类")
                }
            }.padding(.horizontal,15).padding(.top, compact ? 15 : 24).padding(.bottom,13)
            if section=="agent" {
                HStack(spacing:6) {
                    Button {searchFocused=true} label:{Image(systemName:"magnifyingglass").foregroundStyle(.secondary)}
                        .buttonStyle(.borderless).accessibilityLabel("搜索").keyboardShortcut("f",modifiers:.command)
                    TextField("搜索密钥",text:$query).textFieldStyle(.plain).focused($searchFocused)
                        .accessibilityLabel("搜索密钥或项目").accessibilityIdentifier("vault.search")
                    if !query.isEmpty {Button {query=""} label:{Image(systemName:"xmark.circle.fill").foregroundStyle(.secondary)}
                        .buttonStyle(.borderless).accessibilityLabel("清除搜索")}
                }.padding(9).background(.quaternary,in:RoundedRectangle(cornerRadius:8))
                    .padding(.horizontal,12).padding(.bottom,6).onChange(of:query) { _ in load(reset:true,retainSelection:true) }
                HStack {
                    Menu {
                        Picker("用途",selection:$purposeFilter) {
                            Text("全部用途").tag("*")
                            ForEach(CredentialPurpose.options,id:\.id) { type in Text(type.title).tag(type.id) }
                        }
                        if compact {
                            Picker("分组",selection:$categoryFilter) {
                                Text("全部").tag("*");Text("未分组").tag("")
                                ForEach(categories) { category in Text(category.name).tag(category.id) }
                            }
                            Button("管理分组"){conceal();metadataEditor = .category}
                        }
                        if filtered {Button("清除筛选"){purposeFilter="*";categoryFilter="*"}}
                    } label:{Label(filtered ? "已筛选":"筛选",systemImage:"line.3.horizontal.decrease.circle")}
                        .menuStyle(.borderlessButton).fixedSize().accessibilityLabel("筛选密钥")
                    Spacer()
                    if filtered {
                        Button("清除"){purposeFilter="*";categoryFilter="*"}.buttonStyle(.borderless).font(.caption)
                    }
                }.padding(.horizontal,12).padding(.bottom,7)
                .onChange(of:purposeFilter) { _ in load(reset:true,retainSelection:true) }
                .onChange(of:categoryFilter) { _ in load(reset:true,retainSelection:true) }
                if rows.isEmpty {
                    VStack(spacing:8) {
                        Image(systemName:query.isEmpty && !filtered ? "key.horizontal" : "magnifyingglass").font(.title2)
                        Text(query.isEmpty && !filtered ? "还没有密钥":"未找到匹配的密钥").font(.callout)
                        if !filtered && query.isEmpty {Button("新增密钥"){conceal();editor=VaultEditRequest(item:nil)}.buttonStyle(.borderless)}
                    }.padding(18).foregroundStyle(.secondary).frame(maxWidth:.infinity,maxHeight:.infinity)
                } else {
                    List(selection:Binding(get:{selection?.id},set:{id in selection=rows.first{$0.id==id}})) {
                        ForEach(rows) { item in credentialRow(item).tag(item.id) }
                        if hasMore {Button("加载更多"){load(reset:false)}.padding(.vertical,5)}
                    }.listStyle(.plain).accessibilityLabel("密钥列表")
                }
            } else if browserCollections.isEmpty {
                Text("尚未连接浏览器").font(.callout).foregroundStyle(.secondary).padding(16)
                    .frame(maxWidth:.infinity,maxHeight:.infinity)
            } else {
                List(selection:Binding(get:{selectedCollection},set:{id in conceal();selectedCollection=id})) {
                    ForEach(Array(browserCollections.enumerated()),id:\.element.id) { index,collection in
                        HStack(spacing:10) {
                            Image(systemName:"globe").foregroundStyle(Color.accentColor).frame(width:27)
                            VStack(alignment:.leading,spacing:4) {
                                Text("浏览器组 "+String(index+1)).font(.body.weight(.medium))
                                Text(String(collection.categories.filter{!$0.deleted}.count)+" 个分类").font(.caption).foregroundStyle(.secondary)
                            }
                        }.padding(.vertical,7).tag(collection.id)
                    }
                }.listStyle(.plain).accessibilityLabel("浏览器组列表")
            }
            if !notice.isEmpty {
                Text(notice).font(.caption).foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
                    .padding(12).frame(maxWidth:.infinity,alignment:.leading).accessibilityIdentifier("vault.status")
            }
        }.background(Color(nsColor:.controlBackgroundColor))
    }
    private func credentialRow(_ item:CredentialMetadata)->some View {
        HStack(spacing:10) {
            Image(systemName:item.purpose=="password" ? "person.crop.circle" : "key.horizontal")
                .font(.system(size:15,weight:.semibold)).foregroundStyle(Color.accentColor)
                .frame(width:32,height:32).background(Color.accentColor.opacity(0.09),in:RoundedRectangle(cornerRadius:8))
                .accessibilityHidden(true)
            VStack(alignment:.leading,spacing:4) {
                Text(item.name).font(.body.weight(.medium)).lineLimit(1)
                Text(CredentialPurpose.label(item.purpose)+" · "+item.namespace)
                    .font(.caption).foregroundStyle(.secondary).lineLimit(1)
            }
            Spacer(minLength:0)
            if item.isExpired {Image(systemName:"clock.badge.exclamationmark").foregroundStyle(.orange).accessibilityLabel("已过期")}
        }.padding(.vertical,6).accessibilityElement(children:.combine)
    }
    private var emptyDetail:some View {
        VStack(spacing:12) {
            Image(systemName:"key.horizontal").font(.system(size:40,weight:.light))
                .foregroundStyle(.secondary).accessibilityHidden(true)
            Text("选择一项密钥").font(.title2.weight(.semibold))
            Text("查看、复制或更新密钥。").font(.callout).foregroundStyle(.secondary)
        }.padding(24).frame(maxWidth:.infinity,maxHeight:.infinity)
    }
    private var locked:some View {
        VStack(spacing:18) {
            Image(systemName:"lock.shield.fill").font(.system(size:46,weight:.medium))
                .foregroundStyle(Color.accentColor).frame(width:104,height:104)
                .background(Color.accentColor.opacity(0.12),in:RoundedRectangle(cornerRadius:29))
                .accessibilityHidden(true)
            Text("密码与密钥").font(.largeTitle.weight(.semibold))
            Text("验证身份后查看你的密码与密钥。凭据不会进入思源文档。").foregroundStyle(.secondary).multilineTextAlignment(.center).frame(maxWidth:420)
            Button { authenticate("解锁 Agent Hub 安全凭据库") { authorized=true;refreshMetadata();load(reset:true) } } label:{
                Label("解锁",systemImage:"lock.open").frame(minWidth:150)
            }.buttonStyle(.borderedProminent).controlSize(.large).disabled(authenticationInProgress)
            if !notice.isEmpty { Text(notice).font(.callout).foregroundStyle(.secondary) }
        }.frame(maxWidth:.infinity,maxHeight:.infinity)
    }
    private func detail(_ item:CredentialMetadata)->some View {
        ScrollView {
            VStack(alignment:.leading,spacing:18) {
                HStack(alignment:.center,spacing:12) {
                    Image(systemName:"key.horizontal.fill").font(.system(size:23,weight:.medium))
                        .foregroundStyle(Color.accentColor).frame(width:49,height:49)
                        .background(Color.accentColor.opacity(0.10),in:RoundedRectangle(cornerRadius:13)).accessibilityHidden(true)
                    VStack(alignment:.leading,spacing:4) {
                        Text(item.name).font(.title2.weight(.semibold)).fixedSize(horizontal:false,vertical:true)
                            .accessibilityAddTraits(.isHeader)
                        Text(CredentialPurpose.label(item.purpose)).font(.callout).foregroundStyle(.secondary)
                    }
                    Spacer(minLength:0)
                    Button {conceal();editor=VaultEditRequest(item:item)} label:{Text("编辑")}
                        .buttonStyle(.bordered).disabled(authenticationInProgress).accessibilityLabel("编辑密钥内容")
                }
                if item.isExpired {
                    Label("此密钥已过期",systemImage:"clock.badge.exclamationmark")
                        .foregroundStyle(.orange).font(.callout.weight(.medium))
                }
                VStack(alignment:.leading,spacing:12) {
                    Text("密钥").font(.headline)
                    Text(disclosed ?? "••••••••••••••••").font(.system(.body,design:.monospaced))
                        .textSelection(.disabled).frame(maxWidth:.infinity,alignment:.leading)
                        .accessibilityLabel(disclosed ?? "密钥已隐藏")
                    if item.kind == "binary" {
                        Text("此密钥以文件形式保存，不能直接查看。").font(.caption).foregroundStyle(.secondary)
                    } else {
                        ViewThatFits(in:.horizontal) {
                            HStack(spacing:8) {protectedActions(item);Spacer(minLength:0)}
                            VStack(alignment:.leading,spacing:8) {protectedActions(item)}
                        }.controlSize(.regular).disabled(authenticationInProgress)
                    }
                    Text("查看、复制需验证身份。30 秒后自动隐藏。").font(.caption).foregroundStyle(.secondary)
                        .fixedSize(horizontal:false,vertical:true)
                }.padding(16).frame(maxWidth:.infinity,alignment:.leading)
                    .background(Color(nsColor:.controlBackgroundColor),in:RoundedRectangle(cornerRadius:10))
                    .overlay(RoundedRectangle(cornerRadius:10).strokeBorder(Color(nsColor:.separatorColor),lineWidth:0.5))
                VStack(alignment:.leading,spacing:0) {
                    HStack {
                        Text("整理信息").font(.headline)
                        Spacer()
                        Button {conceal();metadataEditor = .classification(item)} label:{Text("编辑分类")}
                            .buttonStyle(.borderless).disabled(authenticationInProgress)
                    }.padding(.bottom,12)
                    infoRow("用途",CredentialPurpose.label(item.purpose))
                    Divider()
                    infoRow("分组",categories.first{$0.id==item.categoryID}?.name ?? "未分组")
                    Divider()
                    infoRow("所属项目",item.namespace)
                    Divider()
                    infoRow("有效期",item.expires.map { Date(timeIntervalSince1970:TimeInterval($0)).formatted(date:.abbreviated,time:.omitted) } ?? "未设置")
                }.padding(14).background(Color(nsColor:.controlBackgroundColor),in:RoundedRectangle(cornerRadius:10))
                    .overlay(RoundedRectangle(cornerRadius:10).strokeBorder(Color(nsColor:.separatorColor),lineWidth:0.5))
                DisclosureGroup(isExpanded:$advancedDetails) {
                    VStack(alignment:.leading,spacing:9) {
                        Text("供 AI 使用的引用").font(.caption).foregroundStyle(.secondary)
                        Text(item.id).font(.system(.callout,design:.monospaced)).textSelection(.enabled)
                            .fixedSize(horizontal:false,vertical:true)
                        Divider()
                        infoRow("历史版本","第 "+String(item.version)+" 版")
                        infoRow("内容格式",item.kind=="text" ? "文本" : item.kind=="binary" ? "文件" : "JSON")
                        Text("仅在授权查看时解密；离开窗口、切换条目或 30 秒后隐藏。复制后 30 秒清理剪贴板（若未被其他内容覆盖）。")
                            .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
                    }.padding(.top,10)
                } label:{Text("高级信息").font(.callout.weight(.medium))}
                    .padding(12).background(Color(nsColor:.controlBackgroundColor).opacity(0.7),in:RoundedRectangle(cornerRadius:8))
            }.padding(22).frame(maxWidth:650,alignment:.leading).frame(maxWidth:.infinity,alignment:.top)
        }.accessibilityLabel("密钥详情")
    }
    private func infoRow(_ label:String,_ value:String)->some View {
        HStack(alignment:.firstTextBaseline,spacing:10) {
            Text(label).font(.callout).foregroundStyle(.secondary)
            Spacer(minLength:0)
            Text(value).font(.callout.weight(.medium)).multilineTextAlignment(.trailing)
                .fixedSize(horizontal:false,vertical:true)
        }.padding(.vertical,8)
    }
    @ViewBuilder private func protectedActions(_ item:CredentialMetadata)->some View {
        Button {
            if disclosed != nil {conceal()} else {reveal(item,copyOnly:false)}
        } label: {
            Label(disclosed == nil ? "查看":"隐藏",systemImage:disclosed == nil ? "eye":"eye.slash")
        }.buttonStyle(.borderedProminent).accessibilityLabel(disclosed == nil ? "验证后查看密钥":"隐藏密钥")
        Button {reveal(item,copyOnly:true)} label:{Label("复制",systemImage:"doc.on.doc")}
            .buttonStyle(.bordered).accessibilityLabel("验证后复制密钥")
    }
    private var browserDetail:some View {
        ScrollView {
            VStack(alignment:.leading,spacing:18) {
                Text("浏览器分类").font(.title2.weight(.semibold)).accessibilityAddTraits(.isHeader)
                Text("通过 VaultFill 同步分类。不同浏览器组分别保存，不会合并。")
                    .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
                if let collectionIndex=browserCollections.firstIndex(where:{$0.id==selectedCollection}) {
                    let collection=browserCollections[collectionIndex]
                    Text("浏览器组 "+String(collectionIndex+1)).font(.headline)
                    if collection.categories.isEmpty {
                        Text("等待浏览器同步分类。").font(.callout).foregroundStyle(.secondary)
                    } else {
                        VStack(alignment:.leading,spacing:0) {
                            ForEach(collection.categories) { category in
                                HStack(spacing:10) {
                                    Image(systemName:category.deleted ? "archivebox":"folder.fill")
                                        .foregroundStyle(category.deleted ? Color.secondary : Color.accentColor).frame(width:25).accessibilityHidden(true)
                                    VStack(alignment:.leading,spacing:4) {
                                        Text(category.name).font(.body.weight(.medium)).fixedSize(horizontal:false,vertical:true)
                                        Text(String(category.recordCount)+" 条已授权记录"+(category.deleted ? " · 已归档":""))
                                            .font(.caption).foregroundStyle(.secondary)
                                    }
                                    Spacer(minLength:0)
                                    if !category.deleted {
                                        Button {conceal();metadataEditor = .browser(collection,category)} label:{Text("重命名")}
                                            .buttonStyle(.borderless).disabled(authenticationInProgress)
                                            .accessibilityLabel("重命名 "+category.name)
                                    }
                                }.padding(.vertical,11).padding(.horizontal,13)
                                if category.id != collection.categories.last?.id {Divider().padding(.leading,48)}
                            }
                        }.background(Color(nsColor:.controlBackgroundColor),in:RoundedRectangle(cornerRadius:10))
                            .overlay(RoundedRectangle(cornerRadius:10).strokeBorder(Color(nsColor:.separatorColor),lineWidth:0.5))
                    }
                    DisclosureGroup("高级信息",isExpanded:$advancedDetails) {
                        VStack(alignment:.leading,spacing:8) {
                            infoRow("浏览器组标识",String(collection.id.prefix(8)))
                            infoRow("目录版本",String(collection.revision))
                            Text("只同步分类与已获授权的网站登录归属；归档分类不会删除凭据。").font(.caption).foregroundStyle(.secondary)
                        }.padding(.top,7)
                    }.padding(10).font(.callout)
                } else {
                    Text("选择一个已连接的浏览器组。").font(.callout).foregroundStyle(.secondary)
                }
            }.padding(22).frame(maxWidth:650,alignment:.leading).frame(maxWidth:.infinity,alignment:.top)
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
    private func load(reset:Bool,retainSelection:Bool=false) {
        let keepID=retainSelection ? selection?.id:nil
        let oldNotice=retainSelection ? notice:""
        if reset {offset=0;rows=[];selection=nil;conceal()}
        do {let loaded=try vault.list(query:query,offset:offset,limit:100,purpose:purposeFilter=="*" ? nil:purposeFilter,categoryID:categoryFilter=="*" ? nil:categoryFilter);rows += loaded;offset += loaded.count;hasMore=loaded.count==100;selection=keepID.flatMap{id in rows.first{$0.id==id}} ?? (reset ? nil:selection);notice=oldNotice}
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
            Text(request.item == nil ? "新增密钥":"更新密钥").font(.title2.weight(.semibold))
            Text("只在本机加密保管；保存前验证身份。更新保留全部历史版本。") .foregroundStyle(.secondary).font(.callout)
            Form {
                TextField("所属项目",text:$namespace).disabled(request.item != nil)
                TextField("名称",text:$name).disabled(request.item != nil)
                Picker("内容格式",selection:$kind) {Text("文本 / 密码").tag("text");Text("JSON").tag("json")}
                if request.item==nil {
                    Picker("用途",selection:$purpose) {ForEach(CredentialPurpose.options,id:\.id){type in Text(type.title).tag(type.id)}}
                    Picker("分组",selection:$category) {Text("未分组").tag("");ForEach(categories){entry in Text(entry.name).tag(entry.id)}}
                }
                SecureField("输入新的凭据内容（不显示旧值）",text:$secret)
                Toggle("设定有效期",isOn:$usesExpiry)
                if usesExpiry {DatePicker("到期时间",selection:$expiry,in:Date()...)}
            }.formStyle(.grouped)
            HStack { Button("取消"){secret="";dismiss()}.keyboardShortcut(.cancelAction);Spacer();Button("验证并保存") {
                    let value=secret;secret="";onSave(namespace,name,value,kind,usesExpiry ? Int64(expiry.timeIntervalSince1970):nil,purpose,category.isEmpty ? nil:category)
                }.buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction).disabled(namespace.isEmpty||name.isEmpty||secret.isEmpty||(usesExpiry&&expiry<=Date())||request.item?.kind=="binary") }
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
                Picker("用途",selection:$purpose) {ForEach(CredentialPurpose.options,id:\.id){type in Text(type.title).tag(type.id)}}
                Picker("分组",selection:$category) {Text("未分组").tag("");ForEach(categories){entry in Text(entry.name).tag(entry.id)}}
            }.formStyle(.grouped)
            Text("只修改分类，密钥本身保持不变。").font(.caption).foregroundStyle(.secondary)
            HStack {Button("取消"){dismiss()}.keyboardShortcut(.cancelAction);Spacer();Button("验证并保存"){onSave(purpose,category.isEmpty ? nil:category)}.buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)}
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
            Text("管理分组").font(.title2.weight(.semibold))
            Form {
                Picker("选择分类",selection:$selected) {Text("新建分类").tag("");ForEach(categories){category in Text(category.name).tag(category.id)}}
                    .onChange(of:selected){id in name=categories.first{$0.id==id}?.name ?? ""}
                TextField("分组名称",text:$name)
            }.formStyle(.grouped)
            Text("支持新建与重命名。不删除或改写凭据。").font(.caption).foregroundStyle(.secondary)
            HStack {Button("取消"){dismiss()}.keyboardShortcut(.cancelAction);Spacer();Button("验证并保存"){onSave(name,categories.first{$0.id==selected})}
                .buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction).disabled(name.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty || name.utf16.count>40)}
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
            Text("重命名浏览器分类").font(.title2.weight(.semibold))
            TextField("分类名称",text:$name).textFieldStyle(.roundedBorder)
            Text("名称会在下次浏览器同步时更新，已有密钥和归属不变。")
                .foregroundStyle(.secondary).font(.callout)
            HStack {Button("取消"){dismiss()}.keyboardShortcut(.cancelAction);Spacer();Button("验证并保存"){onSave(name)}.buttonStyle(.borderedProminent)
                .disabled(name.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty || name.utf16.count>40)}
        }.padding(22).frame(width:450)
    }
}
