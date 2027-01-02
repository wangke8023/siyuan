import {escapeHtmlTextAndAttr as escapeHtml} from "../../util/escape";
import {isRemoteKernel} from "../../util/hostCapabilities";
import {isDisabledFeature} from "../../protyle/util/compatibility";
import {openMemoryManager} from "../../ai/memory/manager";
import {canManageMemory} from "./ai/aiMemory";
/// #if !BROWSER
import {ipcRenderer} from "electron";
import {Constants} from "../../constants";
/// #endif

const isAvailableHost = () => {
    /// #if !BROWSER
    return !isRemoteKernel() && process.platform === "darwin";
    /// #else
    return false;
    /// #endif
};

export const agentHubHidden = () => !isAvailableHost();

export const getAgentHubKeywords = () => {
    const lang = window.siyuan.languages;
    return ["Agent Hub", "VaultFill", lang.agentHubDescription, lang.aiMemory, lang.search, lang.semanticSearch,
        lang.secrets, lang.agentHubBrowserPairings, lang.agentHubBrowserRecords, lang.sync, lang.agentHubSettingsTitle,
        lang.agentHubKnowledgeTitle, lang.agentHubMemoryTitle, lang.agentHubSecurityTitle, lang.agentHubBrowserTitle].filter(Boolean);
};

const countFields = ["keyCount", "versionCount", "browserCollections", "browserLinks", "browserRecords"] as const;
type CountField = typeof countFields[number];
type AgentHubCounts = Record<CountField, number>;

// 渲染层再次校验并只保留聚合字段；不直接渲染本机子进程的输出与错误。
export const parseAgentHubCounts = (value: unknown): AgentHubCounts | null => {
    if (!value || typeof value !== "object" || Array.isArray(value)) return null;
    const input = value as Record<string, unknown>;
    if (input.available !== true || Object.keys(input).length !== countFields.length + 1 ||
        !countFields.every(key => Object.hasOwn(input, key) && Number.isSafeInteger(input[key]) && (input[key] as number) >= 0) ||
        (input.versionCount as number) < (input.keyCount as number)) return null;
    return Object.fromEntries(countFields.map(key => [key, input[key]])) as AgentHubCounts;
};

// Semantic grouped rows and a single disclosure follow Apple HIG Settings and
// Disclosure controls. The native disclosure stays keyboard-accessible and the
// existing IPC actions retain their independent authorization and strict guards.
const metric = (key: CountField, title: string) => `<div class="agent-hub__metric"><span>${escapeHtml(title)}</span><strong data-agent-hub-count="${key}">—</strong></div>`;
const icon = (name: string) => `<svg aria-hidden="true"><use xlink:href="#${name}"></use></svg>`;
const copy = (lang: ILanguages, key: string, fallback: string) => escapeHtml(lang[key] || fallback);

export const genAgentHubHTML = (lang: ILanguages, memoryActive: boolean, semanticActive: boolean, aiAvailable = true) => `<section class="agent-hub" aria-label="Agent Hub">
    <header class="agent-hub__header">
        <div class="agent-hub__heading"><h2>${copy(lang, "agentHubSettingsTitle", "Knowledge & AI")}</h2><p>${copy(lang, "agentHubSettingsIntro", lang.agentHubDescription)}</p></div>
    </header>
    <section class="agent-hub__section">
        <h3>${copy(lang, "agentHubKnowledgeGroup", "Knowledge & memory")}</h3>
        <div class="agent-hub__group">
            <div class="agent-hub__row">
                <span class="agent-hub__icon">${icon("iconSearch")}</span>
                <div class="agent-hub__row-copy"><h4>${copy(lang, "agentHubKnowledgeTitle", lang.search)}</h4><p>${copy(lang, "agentHubKnowledgeSubtitle", "Help AI find relevant content in your notes.")}</p></div>
                <button type="button" class="agent-hub__button b3-button b3-button--outline" data-agent-hub-action="search" aria-label="${copy(lang, "agentHubKnowledgeTitle", lang.search)} · ${escapeHtml(lang.config)}">${escapeHtml(lang.config)}${icon("iconRight")}</button>
            </div>
            <div class="agent-hub__row">
                <span class="agent-hub__icon">${icon("iconBrain")}</span>
                <div class="agent-hub__row-copy"><h4>${copy(lang, "agentHubMemoryTitle", lang.aiMemory)}</h4><p>${copy(lang, "agentHubMemorySubtitle", "Review and organize saved AI memories.")}</p></div>
                <button type="button" class="agent-hub__button b3-button b3-button--outline" data-agent-hub-action="memory" aria-label="${copy(lang, "agentHubMemoryTitle", lang.aiMemory)} · ${escapeHtml(memoryActive ? lang.manage : lang.config)}"${aiAvailable ? "" : " disabled"}>${escapeHtml(memoryActive ? lang.manage : lang.config)}${icon("iconRight")}</button>
            </div>
        </div>
    </section>
    <section class="agent-hub__section">
        <h3>${copy(lang, "agentHubSecurityGroup", "Privacy & connections")}</h3>
        <div class="agent-hub__group">
            <div class="agent-hub__row">
                <span class="agent-hub__icon agent-hub__icon--lock">${icon("iconLock")}</span>
                <div class="agent-hub__row-copy"><h4>${copy(lang, "agentHubSecurityTitle", lang.secrets)}</h4><p>${copy(lang, "agentHubSecuritySubtitle", "Manage keys and passwords in a separate secure window. They never appear in knowledge search.")}</p></div>
                <button type="button" class="agent-hub__button b3-button b3-button--outline" data-agent-hub-action="owner-vault" disabled>${copy(lang, "agentHubOpenVault", lang.manage)}${icon("iconRight")}</button>
                <p class="agent-hub__row-status" data-agent-hub-owner-status role="status" aria-live="polite"></p>
            </div>
            <div class="agent-hub__row">
                <span class="agent-hub__icon">${icon("iconLink")}</span>
                <div class="agent-hub__row-copy"><h4>${copy(lang, "agentHubBrowserTitle", "Browser connection")}</h4><p>${copy(lang, "agentHubBrowserSubtitle", "Connect VaultFill with a one-time code to sync authorized website logins and categories.")}</p></div>
                <button type="button" class="agent-hub__button b3-button b3-button--outline" data-agent-hub-action="pair-new" disabled>${copy(lang, "agentHubConnectNew", lang.agentHubPairNew)}${icon("iconRight")}</button>
            </div>
            <p class="agent-hub__feedback" data-agent-hub-unavailable role="status" aria-live="polite" hidden>${copy(lang, "agentHubConnectionNotice", "The vault and browser connection are temporarily unavailable. Open Advanced options and refresh.")}</p>
            <p class="agent-hub__feedback" data-agent-hub-pair-status role="status" aria-live="polite"></p>
        </div>
    </section>
    <details class="agent-hub__advanced">
        <summary>
            <span class="agent-hub__disclosure-arrow">${icon("iconRight")}</span>
            <span class="agent-hub__row-copy"><strong>${copy(lang, "agentHubAdvancedTitle", "Advanced options")}</strong><span>${copy(lang, "agentHubAdvancedSubtitle", "View service status, record counts and existing connections")}</span></span>
        </summary>
        <div class="agent-hub__advanced-content">
            <article class="agent-hub__diagnostics">
                <div class="agent-hub__status-row">
                    <h4>${copy(lang, "agentHubStatusTitle", "Local service status")}</h4>
                    <span class="agent-hub__badge" data-agent-hub-status role="status" aria-live="polite">${escapeHtml(lang.loading)}</span>
                    <button type="button" class="agent-hub__button b3-button b3-button--outline" data-agent-hub-action="refresh">${icon("iconRefresh")}${escapeHtml(lang.refresh)}</button>
                </div>
                <div class="agent-hub__metric"><span>${escapeHtml(lang.semanticSearch)}</span><strong>${escapeHtml(semanticActive ? lang.aiMemoryStateActive : lang.aiMemoryStateDisabled)}</strong></div>
                <div class="agent-hub__metric"><span>${escapeHtml(lang.aiMemoryState)}</span><strong>${escapeHtml(memoryActive ? lang.aiMemoryStateActive : lang.aiMemoryStateDisabled)}</strong></div>
            </article>
            <article class="agent-hub__diagnostics">
                <h4>${copy(lang, "agentHubAdvancedMetrics", "Data summary")}</h4>
                <div class="agent-hub__metrics">${metric("keyCount", lang.agentHubKeys)}${metric("versionCount", lang.version)}${metric("browserLinks", lang.agentHubBrowserPairings)}${metric("browserCollections", lang.agentHubBrowserCollections)}${metric("browserRecords", lang.agentHubBrowserRecords)}</div>
                <p class="agent-hub__note">${escapeHtml(lang.agentHubVaultIsolation)}</p>
            </article>
            <article class="agent-hub__diagnostics">
                <h4>${copy(lang, "agentHubAdvancedConnection", "Existing connections")}</h4>
                <p class="agent-hub__note">${copy(lang, "agentHubReuseExplanation", lang.agentHubPairInstructions)}</p>
                <button type="button" class="agent-hub__button b3-button b3-button--outline" data-agent-hub-action="pair-reuse" disabled>${escapeHtml(lang.agentHubPairReuse)}</button>
            </article>
        </div>
    </details>
</section>`;

export const pairCodeWasCopied = (value: unknown) => {
    if (!value || typeof value !== "object" || Array.isArray(value)) return false;
    const result = value as Record<string, unknown>;
    return Object.keys(result).length === 2 && result.ok === true && Number.isSafeInteger(result.expiresInSeconds) &&
        (result.expiresInSeconds as number) >= 1 && (result.expiresInSeconds as number) <= 600;
};

const readStatus = async (): Promise<unknown> => {
    if (!isAvailableHost()) return null;
    /// #if !BROWSER
    return ipcRenderer.invoke(Constants.SIYUAN_GET, {cmd: "agentHubStatus"});
    /// #else
    return null;
    /// #endif
};

const requestPairCode = async (reuse: boolean): Promise<unknown> => {
    if (!isAvailableHost()) return null;
    /// #if !BROWSER
    return ipcRenderer.invoke(Constants.SIYUAN_GET, {cmd: "agentHubPairCode", reuse});
    /// #else
    return null;
    /// #endif
};

const requestOwnerVault = async (): Promise<boolean> => {
    if (!isAvailableHost()) return false;
    /// #if !BROWSER
    return await ipcRenderer.invoke(Constants.SIYUAN_GET, {cmd: "agentHubOpenOwnerVault"}) === true;
    /// #else
    return false;
    /// #endif
};

// 面板卸载或重建时，迟到的响应不得更新另一个工作区或旧 DOM。
export const mountAgentHubTab = async (root: HTMLElement) => {
    const lang = window.siyuan.languages;
    const aiEnabled = !isDisabledFeature("ai");
    root.innerHTML = genAgentHubHTML(lang, aiEnabled && Boolean(canManageMemory()), aiEnabled && window.siyuan.config.ai.embedding?.enabled === true, aiEnabled);
    const panel = root.querySelector<HTMLElement>(".agent-hub");
    const refresh = panel.querySelector<HTMLButtonElement>('[data-agent-hub-action="refresh"]');
    const status = panel.querySelector<HTMLElement>("[data-agent-hub-status]");
    const unavailable = panel.querySelector<HTMLElement>("[data-agent-hub-unavailable]");
    const pairNew = panel.querySelector<HTMLButtonElement>('[data-agent-hub-action="pair-new"]');
    const pairReuse = panel.querySelector<HTMLButtonElement>('[data-agent-hub-action="pair-reuse"]');
    const pairStatus = panel.querySelector<HTMLElement>("[data-agent-hub-pair-status]");
    let knownCounts: AgentHubCounts | null = null;
    const ownerButton = panel.querySelector<HTMLButtonElement>('[data-agent-hub-action="owner-vault"]');
    const ownerStatus = panel.querySelector<HTMLElement>("[data-agent-hub-owner-status]");
    let ownerOpening = false;
    let pairing = false;
    let generation = 0;
    const updatePairButtons = () => {
        ownerButton.disabled = ownerOpening || !knownCounts;
        pairNew.disabled = pairing || !knownCounts;
        pairReuse.disabled = pairing || !knownCounts || knownCounts.browserCollections !== 1;
    };
    const load = async () => {
        const current = ++generation;
        refresh.disabled = true;
        knownCounts = null;
        updatePairButtons();
        status.textContent = lang.loading;
        status.removeAttribute("data-active");
        unavailable.hidden = true;
        for (const field of countFields) panel.querySelector(`[data-agent-hub-count="${field}"]`).textContent = "—";
        let counts: AgentHubCounts | null = null;
        try {
            counts = parseAgentHubCounts(await readStatus());
        } catch {
            // 仅显示统一的不可用状态，禁止将原始异常或路径回显到 DOM。
        }
        if (current !== generation || !panel.isConnected || !root.contains(panel)) return;
        refresh.disabled = false;
        status.textContent = counts ? lang.agentHubReady : lang.agentHubUnavailable;
        status.setAttribute("data-active", String(Boolean(counts)));
        knownCounts = counts;
        unavailable.hidden = Boolean(counts);
        updatePairButtons();
        if (!counts) return;
        for (const field of countFields) panel.querySelector(`[data-agent-hub-count="${field}"]`).textContent = counts[field].toLocaleString();
    };
    const pair = async (reuse: boolean) => {
        if (pairing || !knownCounts || (reuse && knownCounts.browserCollections !== 1)) return;
        pairing = true;
        updatePairButtons();
        pairStatus.textContent = "";
        let copied = false;
        try {
            copied = pairCodeWasCopied(await requestPairCode(reuse));
        } catch {
            // 不向渲染内容回显原始错误、集合 ID 或配对码。
        } finally {
            pairing = false;
        }
        if (!panel.isConnected || !root.contains(panel)) return;
        pairStatus.textContent = copied ? lang.agentHubPairCopied : lang.agentHubPairNotCreated;
        updatePairButtons();
        if (copied) void load();
    };
    const openOwner = async () => {
        if (ownerOpening || !knownCounts) return;
        ownerOpening = true;
        ownerStatus.textContent = "";
        updatePairButtons();
        let opened = false;
        try {
            opened = await requestOwnerVault();
        } catch {
            // The native launcher handles errors; do not show process output.
        } finally {
            ownerOpening = false;
        }
        if (!panel.isConnected || !root.contains(panel)) return;
        ownerStatus.textContent = opened ? "" : lang.agentHubUnavailable;
        updatePairButtons();
    };
    const openTab = (name: "ai" | "search") => {
        root.closest(".config__panel")?.querySelector<HTMLElement>(`.config__side [data-name="${name}"]`)?.click();
    };
    panel.addEventListener("click", event => {
        const action = (event.target as HTMLElement).closest<HTMLElement>("[data-agent-hub-action]")?.dataset.agentHubAction;
        if (action === "refresh") void load();
        if (action === "owner-vault") void openOwner();
        if (action === "search") openTab("search");
        if (action === "pair-new") void pair(false);
        if (action === "pair-reuse") void pair(true);
        if (action === "memory") {
            if (!isDisabledFeature("ai") && canManageMemory()) openMemoryManager();
            else if (!isDisabledFeature("ai")) openTab("ai");
        }
    });
    await load();
};
