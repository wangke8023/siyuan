import type {App} from "../index";
import type {AIMemoryRecord, FileTreeFile, SearchBlock} from "../types/api";
import {escapeHtmlTextAndAttr as escape} from "../util/escape";
import {fetchSyncPost} from "../util/fetch";
import {agentHubHidden, parseAgentHubCounts} from "../config/tabs/agentHubTab";
import {openSetting} from "../config";
import {openMemoryManager} from "../ai/memory/manager";
import {canManageMemory} from "../config/tabs/ai/aiMemory";
import {isDisabledFeature} from "../protyle/util/compatibility";
import {newFile, newFileInTree} from "../util/newFile";
import {openFileById} from "../editor/util";
import {openSearch} from "../search/spread";
import {Constants} from "../constants";
import {setTabPosition} from "../layout/tabUtil";
import {genUUID} from "../util/genID";
import {showMessage} from "../dialog/message";
import {parseUriInfo,setNoteBook} from "../util/pathName";
import {genThemeGalleryHtml,mountThemeGallery} from "../config/tabs/themeGallery";
import {appearanceConfigApi,appearanceThemeModeValue,saveThemeMode} from "../config/tabs/appearanceRuntime";
/// #if !BROWSER
import {ipcRenderer} from "electron";
/// #endif

export const SIMPLE_WORKSPACE_OPEN_EDITOR = "siyuan-simple-workspace-open-editor";
type Page = "home" | "knowledge" | "memory" | "vault" | "search" | "editor" | "advanced" | "settings";
type NotebookFolder = {id: string; name: string; path: string};
type RecentDocument = {rootID: string; title?: string; viewedAt?: number};
const zh = {
    home: "首页", knowledge: "知识库", memory: "长期记忆", vault: "密码与密钥", advanced: "高级工作台", editor: "文档编辑",
    settings: "设置", search: "搜索知识和记忆", searchTitle: "搜索结果", welcome: "你的个人知识空间", welcomeDetail: "有用的知识、记忆和凭据，随时为你和 AI 所用。",
    today: "开始", recent: "最近阅读", more: "全部文档", emptyRecent: "你最近打开的文档会显示在这里。",
    knowledgeDetail: "整理项目资料、笔记和经验。", memoryDetail: "保存你希望 AI 下次记得的事情。", vaultDetail: "安全管理账号、密码、API Key 与浏览器保险库。",
    newNote: "写笔记", newMemory: "加记忆", newSecret: "存密钥", back: "返回", browse: "浏览笔记本", locked: "已锁定",
    closed: "已关闭", openOriginal: "前往原版管理", advancedDetail: "完整编辑器、插件、权限、同步和其他专业功能。",
    configure: "功能设置", retry: "重试", loading: "正在加载…", unavailable: "暂时无法读取，请稍后重试。", emptyFolder: "这里还没有文档。",
    emptyMemory: "还没有记忆。添加一条真实且长期有用的信息。", readonly: "当前为只读模式。", remember: "保存记忆",
    memoryLabel: "希望 AI 记住什么？", memoryHint: "请勿在记忆中保存密码、令牌或其他秘密。", scopeHint: "这条记忆用于当前工作空间。",
    cancel: "取消", save: "保存", saving: "正在保存…", saveFailure: "没有确认保存成功。请检查后重试，不会重复创建同一条记忆。",
    memorySaved: "记忆已保存", memoryType: "类型", fact: "事实", preference: "偏好", workflow: "背景经验",
    active: "使用中", candidate: "待确认", review: "待复核", disabled: "已停用", superseded: "已替代",
    manage: "管理记忆", details: "详情", advancedSearch: "高级搜索", searchNoResults: "没有找到匹配内容。", searchEmpty: "输入关键词，查找知识和记忆。",
    searchKnowledge: "知识", searchMemory: "记忆", moreResults: "查看更多", secretTitle: "独立加密保护", secretHelp: "打开保险库后，需要通过本机身份验证才能查看或编辑凭据。此页面不会读取任何密钥内容。",
    openVault: "打开安全保险库", browserConnection: "浏览器连接", browserHelp: "通过 VaultFill 进行授权配对和分类同步。", showMore: "更多", collapse: "收起侧栏",
    noNotebook: "还没有可用笔记本。", unavailableNotebook: "在高级工作台中打开或解锁此笔记本。", complete: "全部已显示", memoryMore: "加载更多", newNotebook:"新建笔记本", notebookName:"笔记本名称", editMemory:"编辑记忆", memoryScopePreserve:"保留此记忆原来的使用范围。", decision:"决策",
    memoryDisabled: "自动记忆尚未启用。可手动查看和保存，或前往功能设置启用自动记忆。", partial: "部分结果暂不可用。",
    existing: "打开的文档", noteFolder: "在此新建笔记", category: "分类和同步", connection: "连接设置", status: "保险库已就绪", appearance:"外观", displayMode:"外观模式", light:"浅色", dark:"深色", system:"跟随系统", settingsDetail:"调整你常用的工作空间偏好。", agentSettings:"AI 与保险库", agentSettingsDetail:"知识查找、自动记忆、浏览器安全连接。", advancedSettings:"高级设置", advancedSettingsDetail:"原版全部选项，插件、快捷键、权限与同步。",
};
const en: typeof zh = {
    home:"Home",knowledge:"Knowledge",memory:"Memory",vault:"Passwords & keys",advanced:"Advanced workspace",editor:"Document editor",
    settings:"Settings", search:"Search knowledge and memory",searchTitle:"Search results",welcome:"Your knowledge space",welcomeDetail:"Knowledge, memories and credentials for you and your AI.",
    today:"Get started",recent:"Recently opened",more:"All documents",emptyRecent:"Your recently opened documents appear here.",
    knowledgeDetail:"Organize project notes and resources.",memoryDetail:"Save things your AI should remember.",vaultDetail:"Secure passwords, API keys and browser vaults.",
    newNote:"New note",newMemory:"New memory",newSecret:"Save a key",back:"Back",browse:"Browse notebooks",locked:"Locked",closed:"Closed",
    openOriginal:"Open advanced workspace",advancedDetail:"Full editor, plugins, permissions, sync and professional tools.",
    configure:"Feature settings",retry:"Retry",loading:"Loading…",unavailable:"Could not load. Please try again.",emptyFolder:"No documents here.",
    emptyMemory:"No memories yet. Save a useful, lasting fact.",readonly:"Read-only workspace.",remember:"Save memory",
    memoryLabel:"What should your AI remember?",memoryHint:"Do not store passwords, tokens or secrets in memories.",scopeHint:"This memory belongs to this workspace.",
    cancel:"Cancel",save:"Save",saving:"Saving…",saveFailure:"Save not confirmed. Retry without duplicating this memory.",memorySaved:"Memory saved",
    memoryType:"Type",fact:"Fact",preference:"Preference",workflow:"Background",active:"Active",candidate:"Pending",review:"Review",disabled:"Disabled",superseded:"Replaced",
    manage:"Manage memory",details:"Details",advancedSearch:"Advanced search",searchNoResults:"No matching results.",searchEmpty:"Enter words to search knowledge and memories.",
    searchKnowledge:"Knowledge",searchMemory:"Memory",moreResults:"More results",secretTitle:"Protected separately",
    secretHelp:"Authenticate locally to view or edit credentials. This page never reads their contents.",openVault:"Open secure vault",
    browserConnection:"Browser connection",browserHelp:"Connect authorized VaultFill browsers and sync categories.",showMore:"More",collapse:"Hide sidebar",
    noNotebook:"No available notebooks.",unavailableNotebook:"Open or unlock this notebook in the advanced workspace.",complete:"All shown",memoryMore:"Load more", newNotebook:"New notebook", notebookName:"Notebook name", editMemory:"Edit memory", memoryScopePreserve:"Keep the original memory scope.", decision:"Decision",
    memoryDisabled:"Automatic memory is off. You can view or save manually, or enable it in settings.",partial:"Some results are unavailable.",
    existing:"Open documents",noteFolder:"New note in this folder",category:"Categories and sync",connection:"Connection settings",status:"Vault ready", appearance:"Appearance", displayMode:"Appearance mode", light:"Light", dark:"Dark", system:"System", settingsDetail:"Adjust your everyday workspace preferences.", agentSettings:"AI and vault", agentSettingsDetail:"Knowledge search, automatic memory and secure browser connections.", advancedSettings:"Advanced settings", advancedSettingsDetail:"All original settings, plugins, shortcuts, permissions and sync.",
};
type Copy = typeof zh;
const language = (): Copy => window.siyuan.config.appearance.lang.startsWith("zh") ? zh : en;
const glyph = (name: string) => `<svg aria-hidden="true"><use xlink:href="#${name}"></use></svg>`;
const btn = (action: string, title: string, ico?: string, primary = false, extra = "") =>
    `<button type="button" class="hub-workspace__button${primary ? " hub-workspace__button--primary" : ""}" data-hub-action="${action}" aria-label="${escape(title)}" title="${escape(title)}" ${extra}>${ico ? glyph(ico) : ""}<span>${escape(title)}</span></button>`;
const navBtn = (page: Page, title: string, ico: string) =>
    `<button type="button" class="hub-workspace__nav-item" data-hub-page="${page}" aria-label="${escape(title)}" title="${escape(title)}">${glyph(ico)}<span>${escape(title)}</span></button>`;
const plain = (value: string) => {
    // Search endpoints can return highlighted HTML; never insert it into live DOM.
    const node = document.createElement("template");
    node.innerHTML = String(value || "").slice(0, 16000);
    return (node.content.textContent || "").trim();
};
const idPattern = /^\d{14}-[a-z0-9]{7}$/;
const safeID = (value: unknown): value is string => typeof value === "string" && idPattern.test(value);
const statusText = (copy: Copy, value: string) => copy[value as keyof Copy] || copy.review;
const validRecent = (value: unknown): RecentDocument[] => Array.isArray(value) ? value.filter((x): x is RecentDocument =>
    !!x && typeof x === "object" && safeID(x.rootID)).slice(0, 8) : [];
const empty = (message: string, icon = "iconFile") => `<div class="hub-workspace__empty">${glyph(icon)}<p>${escape(message)}</p></div>`;
const row = (action: string, id: string, title: string, subtitle = "", icon = "iconFile") =>
    `<button type="button" class="hub-workspace__row" data-hub-action="${action}" data-hub-id="${escape(id)}"><span class="hub-workspace__row-icon">${glyph(icon)}</span><span class="hub-workspace__row-copy"><strong>${escape(title)}</strong>${subtitle ? `<small>${escape(subtitle)}</small>` : ""}</span>${glyph("iconRight")}</button>`;
const section = (title: string, body: string, right = "") => `<section class="hub-workspace__section"><div class="hub-workspace__section-title"><h2>${escape(title)}</h2>${right}</div>${body}</section>`;

export const renderSimpleSidebar = (copy: Copy) => `<nav class="hub-workspace__nav" aria-label="${escape(copy.welcome)}">
    <div class="hub-workspace__identity">${glyph("iconSparkles")}<div><strong>思源</strong><small>Agent Hub</small></div></div>
    <div class="hub-workspace__nav-group">${navBtn("home",copy.home,"iconWorkspace")}${navBtn("knowledge",copy.knowledge,"iconFiles")}${navBtn("memory",copy.memory,"iconBrain")}${navBtn("vault",copy.vault,"iconLock")}</div>
    <div class="hub-workspace__nav-bottom">${navBtn("editor",copy.editor,"iconEdit")}${navBtn("settings",copy.settings,"iconSettings")}${navBtn("advanced",copy.advanced,"iconMore")}</div>
</nav>`;

export const renderSimpleHome = (copy: Copy, docs: RecentDocument[], writable: boolean, loading = false) => `
    <header class="hub-workspace__heading"><p class="hub-workspace__eyebrow">SIYUAN · AGENT HUB</p><h1>${escape(copy.welcome)}</h1><p>${escape(copy.welcomeDetail)}</p></header>
    <div class="hub-workspace__quick">${writable ? btn("new-note",copy.newNote,"iconEdit",true)+btn("new-memory",copy.newMemory,"iconAdd") : ""}${btn("open-vault",copy.newSecret,"iconKey",false,"disabled")}</div>
    <div class="hub-workspace__features">${[
        ["knowledge",copy.knowledge,copy.knowledgeDetail,"iconFiles"],["memory",copy.memory,copy.memoryDetail,"iconBrain"],["vault",copy.vault,copy.vaultDetail,"iconLock"]
    ].map(([p,t,d,i]) => `<button class="hub-workspace__feature" data-hub-page="${p}" type="button"><span>${glyph(i)}</span><strong>${escape(t)}</strong><small>${escape(d)}</small>${glyph("iconRight")}</button>`).join("")}</div>
    ${section(copy.recent, loading ? empty(copy.loading,"iconRefresh") : docs.length ? `<div class="hub-workspace__list">${docs.map(d=>row("open-doc",d.rootID,d.title || copy.editor)).join("")}</div>` : empty(copy.emptyRecent),btn("all-docs",copy.more,"iconRight"))}
`;

const controller = new WeakMap<HTMLElement, {show: (p: Page) => void}>();
export const showSimpleHome = () => { const host=document.getElementById("layouts")?.parentElement; if(host) controller.get(host)?.show("home"); };
export const mountSimpleWorkspace = (app: App) => {
    if (agentHubHidden() || window.siyuan.isPublish || !document.getElementById("toolbar")) return;
    const layouts = document.getElementById("layouts");
    const host = layouts?.parentElement;
    if (!host || controller.has(host)) return;
    const copy = language();
    host.classList.add("hub-workspace");
    const left = document.createElement("aside");
    left.className = "hub-workspace__sidebar";
    left.innerHTML = renderSimpleSidebar(copy);
    host.prepend(left);
    const main = document.createElement("section");
    main.className = "hub-workspace__main";
    main.setAttribute("aria-label", copy.welcome);
    main.innerHTML = `<div class="hub-workspace__toolbar"><div class="hub-workspace__crumb" data-hub-crumb>${escape(copy.home)}</div><form class="hub-workspace__search" role="search">${glyph("iconSearch")}<input type="search" aria-label="${escape(copy.search)}" placeholder="${escape(copy.search)}" autocomplete="off" spellcheck="false"/><kbd>⌘ K</kbd></form>${btn("settings",copy.settings,"iconSettings")}</div><main class="hub-workspace__content" tabindex="-1"></main>`;
    host.append(main);
    const content = main.querySelector<HTMLElement>(".hub-workspace__content")!;
    const search = main.querySelector<HTMLInputElement>("input")!;
    const legacy = [layouts, document.getElementById("dockLeft"),document.getElementById("dockRight")].filter(Boolean) as HTMLElement[];
    const writable = () => !window.siyuan.config.readonly;
    const memoryAvailable = () => !isDisabledFeature("ai");
    let page: Page = "home";
    let generation = 0;
    let folders: NotebookFolder[] = [];
    let files = new Map<string,FileTreeFile>();
    let memRecords: AIMemoryRecord[] = [];
    let memoryOffset = 0;
    let memoryHasMore = false;
    let vaultReady = false;
    let searchQuery = "";
    let searchTimer: number;
    let saving = false;
    let memoryDraft: {text:string; kind:string; operation:string; record?:AIMemoryRecord} | null = null;
    let notebookDraft=false;
    const updateNav = () => {
        left.querySelectorAll<HTMLButtonElement>("[data-hub-page]").forEach(b=>{
            if (b.dataset.hubPage === page) b.setAttribute("aria-current","page"); else b.removeAttribute("aria-current");
        });
        main.querySelector("[data-hub-crumb]")!.textContent = page==="search"?copy.searchTitle:copy[page];
    };
    const heading = (title: string, detail: string, right = "") => `<header class="hub-workspace__heading hub-workspace__heading--row"><div><h1>${escape(title)}</h1><p>${escape(detail)}</p></div><div class="hub-workspace__heading-actions">${right}</div></header>`;
    const current = (g:number) => host.isConnected && generation === g;
    const setContent = (html:string) => {content.innerHTML=html;};
    const safeCall = async (url:string, data:unknown) => {
        try {const result = await fetchSyncPost(url,data,undefined,false);return result.code === 0 ? result.data : null;} catch {return null;}
    };
    const setVaultReady = (ready:boolean) => {
        vaultReady = ready;
        main.querySelectorAll<HTMLButtonElement>('[data-hub-action="open-vault"]').forEach(b=>{b.disabled=!ready;b.setAttribute("aria-label",ready?b.textContent?.trim()||copy.openVault:copy.unavailable);});
    };
    const status = async (g: number) => {
        /// #if !BROWSER
        try {
            const counts=parseAgentHubCounts(await ipcRenderer.invoke(Constants.SIYUAN_GET,{cmd:"agentHubStatus"}));
            if(current(g))setVaultReady(Boolean(counts));
        } catch {if(current(g))setVaultReady(false);}
        /// #endif
    };
    const home = async (g:number) => {
        setContent(renderSimpleHome(copy,[],writable(),true));
        void status(g);
        const data=await safeCall("/api/storage/getRecentDocs",{sortBy:"viewedAt"});
        if(!current(g))return;
        setContent(renderSimpleHome(copy,validRecent(data),writable()));
        setVaultReady(vaultReady);
    };
    const knowledge = async (g:number) => {
        files.clear();
        const folder=folders.at(-1);
        if(!folder) {
            const books=window.siyuan.notebooks || [];
            const notebookForm=notebookDraft&&writable()?`<form class="hub-workspace__draft" data-hub-notebook-form><label for="hub-notebook-name">${escape(copy.notebookName)}</label><input id="hub-notebook-name" maxlength="80" required autocomplete="off"><div class="hub-workspace__draft-actions">${btn("notebook-cancel",copy.cancel)}<button type="submit" class="hub-workspace__button hub-workspace__button--primary">${escape(copy.save)}</button></div><p data-hub-draft-status role="status"></p></form>`:"";
            setContent(heading(copy.knowledge,copy.knowledgeDetail,writable()?btn("new-note",copy.newNote,"iconEdit",true)+btn("notebook-new",copy.newNotebook,"iconAdd"):"")+notebookForm+
                section(copy.browse, books.length ? `<div class="hub-workspace__list">${books.map(b=>row("notebook",b.id,b.name,b.closed?copy.closed:b.encrypted&&!b.unlocked?copy.locked:"","iconFolder")).join("")}</div>` : empty(copy.noNotebook,"iconFolder") + btn("advanced",copy.openOriginal,"iconRight")));
            if(notebookDraft)requestAnimationFrame(()=>content.querySelector<HTMLInputElement>("#hub-notebook-name")?.focus());
            return;
        }
        const top=heading(folder.name,copy.knowledgeDetail,btn("folder-back",copy.back,"iconLeft")+(writable()?btn("folder-new",copy.noteFolder,"iconEdit",true):""));
        setContent(top+empty(copy.loading,"iconRefresh"));
        const result=await safeCall("/api/filetree/listDocsByPath",{notebook:folder.id,path:folder.path,maxListCount:200,showHidden:false});
        if(!current(g))return;
        if(!result || !Array.isArray(result.files)) {setContent(top+empty(copy.unavailableNotebook,"iconLock")+btn("advanced",copy.openOriginal,"iconRight"));return;}
        for(const file of result.files) if(safeID(file?.id)&&typeof file.path==="string")files.set(file.id,file);
        const items=[...files.values()].map(f=>`<div class="hub-workspace__doc-row">${row("open-doc",f.id,String(f.name||f.name1||copy.editor).replace(/\.sy$/,""),"","iconFile")}${f.subFileCount>0?btn("folder-child",copy.browse,"iconFolder",false,`data-hub-id="${escape(f.id)}"`):""}</div>`).join("");
        setContent(top+section(copy.knowledge,items?`<div class="hub-workspace__list">${items}</div>`:empty(copy.emptyFolder),btn("advanced",copy.openOriginal,"iconRight")));
    };
    const memoryItem = (item:AIMemoryRecord) => {
        const key=String(item.id||"");
        return `<details class="hub-workspace__memory-item" data-memory-id="${escape(key)}"><summary><span class="hub-workspace__memory-text">${escape(item.content || "")}</span><span class="hub-workspace__pill" data-state="${escape(item.state)}">${escape(statusText(copy,item.state))}</span></summary><div class="hub-workspace__memory-detail"><p>${escape(item.content || "")}</p><small>${escape(item.scope==="workspace"?copy.scopeHint:copy.memoryScopePreserve)} · ${escape(item.updated?.slice(0,10) || "")}</small>${page==="memory"&&writable()&&memoryAvailable()?btn("edit-memory",copy.editMemory,"iconEdit",false,`data-hub-id="${escape(key)}"`):""}</div></details>`;
    };
    const draftHTML = () => memoryDraft && `<form class="hub-workspace__draft" data-hub-memory-form><label for="hub-new-memory">${escape(memoryDraft.record?copy.editMemory:copy.memoryLabel)}</label><textarea id="hub-new-memory" rows="4" maxlength="8000" required>${escape(memoryDraft.text)}</textarea><p>${escape(copy.memoryHint)} ${escape(memoryDraft.record?copy.memoryScopePreserve:copy.scopeHint)}</p><label for="hub-kind">${escape(copy.memoryType)}</label><select id="hub-kind"><option value="fact">${escape(copy.fact)}</option><option value="preference">${escape(copy.preference)}</option><option value="background">${escape(copy.workflow)}</option><option value="decision">${escape(copy.decision)}</option></select><div class="hub-workspace__draft-actions">${btn("cancel-memory",copy.cancel)}<button class="hub-workspace__button hub-workspace__button--primary" type="submit">${escape(copy.save)}</button></div><p data-hub-draft-status role="status"></p></form>`;
    const renderMemory = (partial=false,failed=false) => {
        const action=writable()&&memoryAvailable()?btn("new-memory",copy.newMemory,"iconAdd",true):"";
        setContent(heading(copy.memory,copy.memoryDetail,action+btn("memory-manage",copy.manage,"iconMore"))+
            (!memoryAvailable()?empty(copy.unavailable):"")+
            (memoryAvailable()&&!canManageMemory()? `<div class="hub-workspace__notice">${escape(copy.memoryDisabled)}${btn("memory-settings",copy.configure)}</div>`:"")+
            (memoryDraft?draftHTML():"")+
            (failed?empty(copy.unavailable)+btn("retry",copy.retry):section(copy.memory,memRecords.length?`<div class="hub-workspace__list">${memRecords.map(memoryItem).join("")}</div>`:empty(copy.emptyMemory,"iconBrain"),memoryHasMore?btn("memory-more",copy.memoryMore):""))+
            (partial?`<p class="hub-workspace__notice">${escape(copy.partial)}</p>`:""));
        if(memoryDraft) {
            const select=content.querySelector<HTMLSelectElement>("#hub-kind");if(select)select.value=memoryDraft.kind;
            if(saving)content.querySelectorAll<HTMLButtonElement>('[data-hub-memory-form] button').forEach(b=>b.disabled=true);
        }
    };
    const loadMemory = async (g:number,append=false) => {
        if(!memoryAvailable()){renderMemory(false,true);return;}
        if(!append){memRecords=[];memoryOffset=0;memoryHasMore=false;setContent(heading(copy.memory,copy.memoryDetail)+empty(copy.loading,"iconRefresh"));}
        const data=await safeCall("/api/ai/memory/list",{query:"",limit:30,offset:memoryOffset});
        if(!current(g))return;
        if(!data||!Array.isArray(data.records)){renderMemory(false,true);return;}
        const incoming=data.records as AIMemoryRecord[];
        memRecords=[...memRecords,...incoming.filter(x=>!!x && typeof x.content==="string"&&!memRecords.some(r=>r.id===x.id))];
        memoryOffset+=incoming.length;memoryHasMore=incoming.length===30;
        renderMemory(Boolean(data.incomplete));
        if(!append && memoryDraft) requestAnimationFrame(()=>content.querySelector<HTMLTextAreaElement>("#hub-new-memory")?.focus());
    };
    const saveMemory=async () => {
        if(!memoryDraft||saving||!writable()||!memoryAvailable())return;
        const textarea=content.querySelector<HTMLTextAreaElement>("#hub-new-memory");
        const select=content.querySelector<HTMLSelectElement>("#hub-kind");
        if(!textarea||!select)return;
        const text=textarea.value.trim();
        if(!text)return;
        if(memoryDraft.text!==text||memoryDraft.kind!==select.value)memoryDraft={...memoryDraft,text,kind:select.value,operation:genUUID()};
        const draft=memoryDraft;
        saving=true;
        const g=generation;
        const form=content.querySelector<HTMLFormElement>("[data-hub-memory-form]");
        const setSaving=(active:boolean)=>{form?.querySelectorAll<HTMLButtonElement>("button").forEach(b=>b.disabled=active);};
        setSaving(true);
        form?.querySelector("[data-hub-draft-status]")!.replaceChildren(copy.saving);
        const result=await safeCall("/api/ai/memory/save",{content:draft.text,kind:draft.kind,operationId:draft.operation,id:draft.record?.id,revision:draft.record?.revision||"missing",scope:draft.record?.scope||"workspace",subject:draft.record?.subject||"user",state:draft.record?.state||"active"});
        saving=false;
        if(result?.saved===true){memoryDraft=null;if(current(g)){showMessage(copy.memorySaved);void loadMemory(g);}return;}
        if(current(g)){setSaving(false);form?.querySelector("[data-hub-draft-status]")!.replaceChildren(copy.saveFailure);}
    };
    const vault=(g:number)=>{
        setContent(heading(copy.vault,copy.vaultDetail)+`<div class="hub-workspace__vault-hero"><span>${glyph("iconLock")}</span><h2>${escape(copy.secretTitle)}</h2><p>${escape(copy.secretHelp)}</p>${btn("open-vault",copy.openVault,"iconKey",true,"disabled")}</div>`+
            section(copy.browserConnection,`<div class="hub-workspace__list">${row("hub-settings","sync",copy.category,copy.browserHelp,"iconCloud")}</div>`));
        setVaultReady(false);void status(g);
    };
    const settings = () => {
        const mode=appearanceThemeModeValue();
        setContent(heading(copy.settings,copy.settingsDetail)+section(copy.appearance,
            `<div class="hub-workspace__list hub-workspace__preferences"><label class="hub-workspace__pref-row" for="appearance.__themeMode"><span>${escape(copy.displayMode)}</span><select id="appearance.__themeMode" ${writable()?"":"disabled"} aria-label="${escape(copy.displayMode)}"><option value="0">${escape(copy.light)}</option><option value="1">${escape(copy.dark)}</option><option value="2">${escape(copy.system)}</option></select></label><div class="hub-workspace__theme-picker">${genThemeGalleryHtml(window.siyuan.config.appearance,window.siyuan.languages,!writable())}</div></div>`) +
            section(copy.configure,`<div class="hub-workspace__list">${row("hub-settings","ai",copy.agentSettings,copy.agentSettingsDetail,"iconBrain")}${row("advanced-settings","all",copy.advancedSettings,copy.advancedSettingsDetail,"iconSettings")}</div>`));
        const select=content.querySelector<HTMLSelectElement>("select");
        if(select){select.value=String(mode);select.addEventListener("change",()=>{const value=Number(select.value);if(writable()&&[0,1,2].includes(value))saveThemeMode(value);});}
        mountThemeGallery(content,()=>window.siyuan.config.appearance,()=>!writable(),(key,name)=>appearanceConfigApi.patch(key,name));
    };
    const find = async(g:number) => {
        const q=searchQuery.trim();
        setContent(heading(copy.searchTitle,q || copy.searchEmpty,btn("advanced-search",copy.advancedSearch,"iconSearch"))+empty(q?copy.loading:copy.searchEmpty,"iconSearch"));
        if(!q)return;
        const [docs, memories]=await Promise.all([safeCall("/api/search/fullTextSearchBlock",{query:q,method:0,groupBy:0,page:1,pageSize:30,searchHPath:true,mergeDatabaseMirrors:true}),memoryAvailable()?safeCall("/api/ai/memory/list",{query:q,limit:20,offset:0}):Promise.resolve(null)]);
        if(!current(g))return;
        const blocks:Array<SearchBlock>=Array.isArray(docs?.blocks)?docs.blocks.filter((x:SearchBlock)=>x&&safeID(x.id)): [];
        const matched:Array<AIMemoryRecord>=Array.isArray(memories?.records)?memories.records.filter((x:AIMemoryRecord)=>x&&typeof x.content==="string"):[];
        const results = blocks.map(b=>row("open-doc",b.id,plain(b.hPath || b.name || b.content || copy.editor),plain(b.content || "").slice(0,200))).join("");
        setContent(heading(copy.searchTitle,q,btn("advanced-search",copy.advancedSearch,"iconSearch"))+
            section(copy.searchKnowledge,results?`<div class="hub-workspace__list">${results}</div>`:empty(docs?copy.searchNoResults:copy.unavailable,"iconSearch"))+
            (memoryAvailable()?section(copy.searchMemory,matched.length?`<div class="hub-workspace__list">${matched.map(memoryItem).join("")}</div>`:empty(memories?copy.searchNoResults:copy.unavailable,"iconBrain")):""));
    };
    const show=(next:Page,focus=false)=>{
        if(saving && next!==page) return;
        window.clearTimeout(searchTimer);
        page=next;
        const g=++generation;
        const native=page==="editor"||page==="advanced";
        host.dataset.hubMode=page;
        document.body.dataset.hubWorkspaceMode=page;
        main.hidden=native;
        legacy.forEach(e=>{e.inert=!native;if(!native)e.setAttribute("aria-hidden","true");else e.removeAttribute("aria-hidden");});
        updateNav();
        if(native){requestAnimationFrame(()=>setTabPosition(false,true));return;}
        if(page==="home"){vaultReady=false;void home(g);}
        if(page==="knowledge")void knowledge(g);
        if(page==="memory")void loadMemory(g);
        if(page==="vault")vault(g);
        if(page==="search")void find(g);
        if(page==="settings")settings();
        if(focus)requestAnimationFrame(()=>{if(current(g)&&document.activeElement!==search)content.focus({preventScroll:true});});
    };
    controller.set(host,{show});
    const editDocument=(id:string)=>{if(!safeID(id))return;show("editor");void openFileById({app,id,removeCurrentTab:false});};
    const openVault=async()=>{
        if(!vaultReady)return;
        /// #if !BROWSER
        setVaultReady(false);
        try{const ok=await ipcRenderer.invoke(Constants.SIYUAN_GET,{cmd:"agentHubOpenOwnerVault"});if(ok!==true)showMessage(copy.unavailable);}
        catch{showMessage(copy.unavailable);}
        finally{void status(generation);}
        /// #endif
    };
    host.addEventListener("click",event=>{
        const button=(event.target as HTMLElement).closest<HTMLButtonElement>("[data-hub-page],[data-hub-action]");
        if(!button || (!left.contains(button)&&!main.contains(button)))return;
        if(button.dataset.hubPage){const p=button.dataset.hubPage as Page;if(p==="knowledge")folders=[];show(p,true);return;}
        const a=button.dataset.hubAction,id=button.dataset.hubId;
        if(a==="settings")show("settings");
        else if(a==="advanced-settings"){show("advanced");openSetting(app,"appearance");}
        else if(a==="hub-settings")openSetting(app,"agentHub");
        else if(a==="open-vault")void openVault();
        else if(a==="advanced")show("advanced");
        else if(a==="all-docs"){folders=[];show("knowledge");}
        else if(a==="retry")show(page);
        else if(a==="open-doc")editDocument(id!);
        else if(a==="new-note"&&writable()){if(!window.siyuan.notebooks.some(b=>!b.closed&&(!b.encrypted||b.unlocked))){folders=[];notebookDraft=true;show("knowledge");}else{show("editor");newFile(app);}}
        else if(a==="notebook-new"&&writable()){notebookDraft=true;show("knowledge");}
        else if(a==="notebook-cancel"){notebookDraft=false;show("knowledge");}
        else if(a==="notebook"){
            const b=window.siyuan.notebooks.find(x=>x.id===id);
            if(!b)return;
            if(b.closed||b.encrypted&&!b.unlocked){showMessage(copy.unavailableNotebook);show("advanced");return;}
            folders=[{id:b.id,name:b.name,path:"/"}];show("knowledge");
        }
        else if(a==="folder-back"){folders.pop();show("knowledge");}
        else if(a==="folder-child"){const f=files.get(id!);if(f&&folders.length){folders.push({id:folders[0].id,name:f.name,path:f.path});show("knowledge");}}
        else if(a==="folder-new"&&folders.length&&writable()){const f=folders.at(-1)!;show("editor");newFileInTree(app,f.id,f.path);}
        else if(a==="new-memory"&&writable()&&memoryAvailable()){memoryDraft=memoryDraft||{text:"",kind:"fact",operation:genUUID()};if(page!=="memory")show("memory");else renderMemory();requestAnimationFrame(()=>content.querySelector<HTMLTextAreaElement>("#hub-new-memory")?.focus());}
        else if(a==="edit-memory"&&writable()&&memoryAvailable()&&!saving){const selected=memRecords.find(m=>m.id===id);if(!selected){show("memory");return;}memoryDraft={text:selected.content,kind:selected.kind,operation:genUUID(),record:selected};renderMemory();requestAnimationFrame(()=>content.querySelector<HTMLTextAreaElement>("#hub-new-memory")?.focus());}
        else if(a==="cancel-memory"&&!saving){memoryDraft=null;renderMemory();}
        else if(a==="memory-more")void loadMemory(generation,true);
        else if(a==="memory-settings")openSetting(app,"ai");
        else if(a==="memory-manage"){if(canManageMemory())openMemoryManager();else openSetting(app,"ai");}
        else if(a==="advanced-search"){show("advanced");void openSearch({app,hotkey:Constants.DIALOG_GLOBALSEARCH,key:searchQuery});}
    });
    main.addEventListener("submit",e=>{
        if((e.target as HTMLElement).matches(".hub-workspace__search")){e.preventDefault();searchQuery=search.value.trim();show("search");}
        else if((e.target as HTMLElement).matches("[data-hub-memory-form]")){e.preventDefault();void saveMemory();}
        else if((e.target as HTMLElement).matches("[data-hub-notebook-form]")){
            e.preventDefault();const form=e.target as HTMLFormElement;const input=form.querySelector<HTMLInputElement>("input");
            const name=input?.value.trim();if(!name||saving||!writable())return;saving=true;
            form.querySelectorAll<HTMLButtonElement>("button").forEach(b=>b.disabled=true);
            void (async()=>{const result=await safeCall("/api/notebook/createNotebook",{name});saving=false;
                if(result?.notebook?.id){notebookDraft=false;await setNoteBook();folders=[{id:result.notebook.id,name:result.notebook.name,path:"/"}];show("knowledge");}
                else {form.querySelectorAll<HTMLButtonElement>("button").forEach(b=>b.disabled=false);form.querySelector("[data-hub-draft-status]")!.textContent=copy.unavailable;}
            })();
        }
    });
    main.addEventListener("input",e=>{
        if(e.target===search){if((e as InputEvent).isComposing)return;window.clearTimeout(searchTimer);searchTimer=window.setTimeout(()=>{searchQuery=search.value.trim();show("search");},300);}
        else if(memoryDraft&&(e.target as HTMLElement).id==="hub-new-memory"){const text=(e.target as HTMLTextAreaElement).value;if(memoryDraft.text!==text){memoryDraft.text=text;memoryDraft.operation=genUUID();}}
    });
    search.addEventListener("compositionend",()=>{window.clearTimeout(searchTimer);searchTimer=window.setTimeout(()=>{searchQuery=search.value.trim();show("search");},300);});
    window.addEventListener("keydown",e=>{
        const dialogOpen=[...document.querySelectorAll<HTMLElement>(".b3-dialog--open")].some(el=>
            el.getClientRects().length>0 && getComputedStyle(el).visibility!=="hidden" && getComputedStyle(el).display!=="none");
        const editing=e.target instanceof HTMLElement && e.target.isContentEditable;
        if(e.metaKey&&!e.altKey&&!e.ctrlKey&&!e.shiftKey&&e.key.toLowerCase()==="k"&&!dialogOpen&&!(main.hidden&&editing)){
            e.preventDefault();e.stopImmediatePropagation();if(main.hidden)show("home");search.focus();search.select();
        }
    },true);
    window.addEventListener(SIMPLE_WORKSPACE_OPEN_EDITOR,()=>{if(page!=="advanced"&&page!=="editor")show("editor");});
    // A real launch URL must keep its explicit document destination. Normal
    // restores retain their existing editor tabs behind the Home navigation.
    show(parseUriInfo().id ? "editor" : "home");
};
