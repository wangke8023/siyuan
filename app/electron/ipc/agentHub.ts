// Agent Hub 只向已登记的本地内核页面返回保险库聚合计数；不提供任意命令、文件或凭据读取能力。
import {execFile} from "node:child_process";
import {realpath} from "node:fs/promises";
import {homedir} from "node:os";
import {resolve} from "node:path";
import {APP_INDEX_PAGE, APP_PAGE, SETTINGS_PAGE, WINDOW_PAGE} from "../shared/pagePaths";
import {paths} from "../shared/runtime";
import {AGENT_HUB_BUNDLE_ID} from "../shared/agentHubDistribution";
import type {GetHandler} from "./getContract";
type GetContext = Parameters<GetHandler>[0];

export type AgentHubStatus = {available: false} | {
    available: true;
    keyCount: number;
    versionCount: number;
    browserCollections: number;
    browserLinks: number;
    browserRecords: number;
};

const unavailable = (): AgentHubStatus => ({available: false});
const fieldNames = ["ok", "plaintext_output", "key_count", "version_count", "browser_collections", "browser_links", "browser_records"];
const safeCount = (value: unknown): value is number => Number.isSafeInteger(value) && (value as number) >= 0;

export const parseAgentHubStatus = (text: string): AgentHubStatus => {
    if (text.length > 8192) return unavailable();
    try {
        const data: unknown = JSON.parse(text);
        if (!data || typeof data !== "object" || Array.isArray(data) ||
            Object.keys(data).length !== fieldNames.length || !fieldNames.every(key => Object.hasOwn(data, key))) return unavailable();
        const {ok, plaintext_output, key_count, version_count, browser_collections, browser_links, browser_records} =
            data as Record<string, unknown>;
        if (ok !== true || plaintext_output !== false || !safeCount(key_count) || !safeCount(version_count) ||
            version_count < key_count || !safeCount(browser_collections) || !safeCount(browser_links) ||
            !safeCount(browser_records)) return unavailable();
        return {available: true, keyCount: key_count, versionCount: version_count, browserCollections: browser_collections,
            browserLinks: browser_links, browserRecords: browser_records};
    } catch {
        return unavailable();
    }
};

const agentHubContextAllowed = ({isMainFrame, initialized, kernelTarget, event, window}: GetContext): boolean => {
    if (paths.agentHubIsolated || !isMainFrame || !window || window.isDestroyed() || !kernelTarget || kernelTarget.mode !== "local") return false;
    try {
        const url = new URL(event.sender.getURL());
        if (url.origin !== kernelTarget.origin || !["http:", "https:"].includes(url.protocol) ||
            !["127.0.0.1", "localhost", "[::1]"].includes(url.hostname)) return false;
        // 原生设置窗口由主进程登记目标，使用独立的批准令牌；它不走普通工作区初始化握手。
        if (url.pathname === SETTINGS_PAGE) return url.searchParams.has("settingsWindowToken");
        return initialized && [APP_PAGE, APP_INDEX_PAGE, WINDOW_PAGE].includes(url.pathname);
    } catch {
        return false;
    }
};

export const agentHubStatusAllowed = (context: GetContext): boolean =>
    Object.keys(context.data).length === 1 && Object.hasOwn(context.data, "cmd") && context.data.cmd === "agentHubStatus" && agentHubContextAllowed(context);

const runLocalCommand = (command: "status" | "pair-new" | "pair-reuse"): Promise<string | undefined> => {
    if (process.platform !== "darwin") return Promise.resolve(undefined);
    const script = resolve(paths.isDevEnv ? resolve(__dirname, "../..") : process.resourcesPath,
        "agent-hub/secure-vault/agent_hub/hubctl.py");
    // 不接受来自渲染层或环境变量的路径、参数与命令。固定 Python 与三个受限子命令，避免继承模型密钥环境。
    const args = command === "status" ? ["status"] : command === "pair-new" ?
        ["browser-pair-code", "--clipboard"] : ["browser-pair-code", "--reuse-single-collection", "--clipboard"];
    return new Promise(done => {
        execFile("/opt/homebrew/bin/python3.11", ["-E", "-s", "-B", script, ...args], {
            cwd: resolve(script, ".."),
            env: {HOME: homedir(), PATH: "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin", LANG: "en_US.UTF-8"},
            encoding: "utf8", timeout: 6000, maxBuffer: 8192, windowsHide: true,
        }, (error, stdout) => done(error ? undefined : stdout));
    });
};

const readLocalStatus = async (): Promise<AgentHubStatus> => parseAgentHubStatus(await runLocalCommand("status") ?? "");

export const createAgentHubStatusHandler = (read = readLocalStatus): GetHandler => {
    let pending: Promise<AgentHubStatus> | undefined;
    return async context => {
        if (!agentHubStatusAllowed(context)) return unavailable();
        if (!pending) pending = Promise.resolve().then(read).catch(unavailable).finally(() => { pending = undefined; });
        const result = await pending;
        // 等待本机进程期间页面可能导航、权限可能变化；检查发送页面仍匹配原目标。
        if (!agentHubStatusAllowed(context)) return unavailable();
        return result;
    };
};

export type AgentHubPairResult = {ok: boolean; expiresInSeconds: number};
const pairNotCreated = (): AgentHubPairResult => ({ok: false, expiresInSeconds: 0});

export const parseAgentHubPairResult = (text: string): AgentHubPairResult => {
    if (text.length > 8192) return pairNotCreated();
    try {
        const data: unknown = JSON.parse(text);
        if (!data || typeof data !== "object" || Array.isArray(data) || Object.keys(data).length !== 4) return pairNotCreated();
        const result = data as Record<string, unknown>;
        if (result.ok !== true || typeof result.collection_id !== "string" || !result.collection_id ||
            result.pair_code !== "copied_to_clipboard" || !safeCount(result.expires_in_seconds) ||
            result.expires_in_seconds < 1 || result.expires_in_seconds > 600) return pairNotCreated();
        return {ok: true, expiresInSeconds: result.expires_in_seconds};
    } catch {
        return pairNotCreated();
    }
};

const agentHubPairAllowed = (context: GetContext): boolean => Object.keys(context.data).length === 2 && Object.hasOwn(context.data, "cmd") && Object.hasOwn(context.data, "reuse") &&
    context.data.cmd === "agentHubPairCode" && typeof context.data.reuse === "boolean" && agentHubContextAllowed(context);

type PairConfirm = (context: GetContext, reuse: boolean) => Promise<boolean>;
type PairNotice = (context: GetContext) => Promise<void>;

const confirmLocalPairing: PairConfirm = async (context, reuse) => {
    const {app, dialog} = await import("electron");
    if (!agentHubPairAllowed(context)) return false;
    const chinese = app.getLocale().startsWith("zh");
    const message = reuse ? (chinese ? "复用唯一的 VaultFill 凭据集合？" : "Pair with the single existing VaultFill collection?") :
        (chinese ? "新建独立的 VaultFill 凭据集合？" : "Pair with a new, independent VaultFill collection?");
    const detail = chinese ?
        (reuse ? "配对后浏览器会与该集合同步。请确认它们属于同一账号和用途，不混合个人与公司凭据。" : "新集合与已有集合独立，不会自动合并。") +
        "一次性配对码有效期为 10 分钟，确认后写入系统剪贴板。只粘贴到 VaultFill 配对字段。" :
        (reuse ? "The browser will synchronize with this collection. Make sure the account and purpose match; never mix personal and company credentials. " : "The new collection stays separate from existing collections and is not merged. ") +
        "A one-time code valid for 10 minutes will be copied to the clipboard. Paste it only into VaultFill's pairing field.";
    const response = await dialog.showMessageBox(context.window!, {type: "warning", title: "Agent Hub · VaultFill", message, detail,
        buttons: chinese ? ["取消", "复制一次性配对码"] : ["Cancel", "Copy one-time pairing code"], defaultId: 0, cancelId: 0, noLink: true});
    return response.response === 1;
};

const showReuseNotice: PairNotice = async context => {
    const {app, dialog} = await import("electron");
    if (!agentHubPairAllowed(context)) return;
    const chinese = app.getLocale().startsWith("zh");
    await dialog.showMessageBox(context.window!, {type: "info", title: "Agent Hub · VaultFill",
        message: chinese ? "仅可复用唯一的现有集合" : "Exactly one collection must exist to reuse it",
        detail: chinese ? "为防止混合个人与公司凭据，零个或多个集合时不允许自动复用。" :
            "Automatic reuse is not allowed when zero or multiple collections exist, to avoid mixing personal and company credentials."});
};

export const createAgentHubPairHandler = ({read = readLocalStatus, confirm = confirmLocalPairing,
    notice = showReuseNotice, run = async (reuse: boolean) => parseAgentHubPairResult(await runLocalCommand(reuse ? "pair-reuse" : "pair-new") ?? ""),
}: {read?: () => Promise<AgentHubStatus>; confirm?: PairConfirm; notice?: PairNotice; run?: (reuse: boolean) => Promise<AgentHubPairResult>} = {}): GetHandler => {
    let busy = false;
    return async context => {
        if (busy || !agentHubPairAllowed(context)) return pairNotCreated();
        busy = true;
        try {
            const reuse = context.data.reuse === true;
            const status = await read();
            if (!agentHubPairAllowed(context) || !status.available) return pairNotCreated();
            if (reuse && status.browserCollections !== 1) {
                await notice(context);
                return pairNotCreated();
            }
            if (!await confirm(context, reuse) || !agentHubPairAllowed(context)) return pairNotCreated();
            const result = await run(reuse);
            return agentHubPairAllowed(context) ? result : pairNotCreated();
        } catch {
            return pairNotCreated();
        } finally {
            busy = false;
        }
    };
};

// The helper is part of this app's signed distribution, not an arbitrary user
// path, a URL, an external bundle-ID lookup, or a command supplied by a page.
const openOwnerVaultAllowed = (context: GetContext): boolean =>
    Object.keys(context.data).length === 1 && context.data.cmd === "agentHubOpenOwnerVault" && agentHubContextAllowed(context);

const confirmOwnerVault = async (context: GetContext): Promise<boolean> => {
    const {app, dialog} = await import("electron");
    if (!openOwnerVaultAllowed(context)) return false;
    const chinese = app.getLocale().startsWith("zh");
    const choice = await dialog.showMessageBox(context.window!, {
        type: "question", title: "Agent Hub",
        message: chinese ? "打开独立的安全凭据库？" : "Open the separate secure credential vault?",
        detail: chinese ? "凭据仅在独立原生应用中查看和更新，每次敏感操作需验证本机身份。" :
            "Credentials can only be viewed and updated in the separate native app, with device-owner authentication for sensitive actions.",
        buttons: chinese ? ["取消", "打开"] : ["Cancel", "Open"],
        defaultId: 0, cancelId: 0, noLink: true,
    });
    return choice.response === 1;
};

const fixedLocalCommand = (command: string, args: string[]): Promise<boolean> => new Promise(done => {
    execFile(command, args, {
        cwd: "/", env: {HOME: homedir(), PATH: "/usr/bin:/bin:/usr/sbin:/sbin", LANG: "en_US.UTF-8"},
        encoding: "utf8", timeout: 10000, maxBuffer: 8192, windowsHide: true,
    }, error => done(!error));
});

const launchPinnedOwnerVault = async (stillAllowed: () => boolean): Promise<boolean> => {
    if (process.platform !== "darwin" || paths.isDevEnv || !paths.agentHubHomeDir || paths.agentHubIsolated) return false;
    const root = await realpath(process.resourcesPath);
    // 子包是父包签名封装的资源；单独检查子包 identifier 不足以防止被替换。
    const parentBundle = resolve(root, "../..");
    if (!await fixedLocalCommand("/usr/bin/codesign", ["--verify", "--deep", "--strict",
        `-R=identifier "${AGENT_HUB_BUNDLE_ID}"`, parentBundle])) return false;
    const bundle = resolve(root, "agent-hub/owner-vault/AgentHubOwnerVault.app");
    // Reject symlink substitution, including an intermediate path component.
    if (await realpath(bundle) !== bundle ||
        await realpath(resolve(bundle, "Contents/MacOS/AgentHubOwnerVault")) !== resolve(bundle, "Contents/MacOS/AgentHubOwnerVault")) return false;
    if (!await fixedLocalCommand("/usr/bin/codesign", ["--verify", "--deep", "--strict",
        '-R=identifier "org.siyuan.agenthub.ownervault"', bundle])) return false;
    // Use the absolute app path and a fresh instance, never a bundle ID or
    // renderer-controlled argument. The native helper reads its own local store.
    return stillAllowed() && fixedLocalCommand("/usr/bin/open", ["-n", "-a", bundle]);
};

export const createAgentHubOwnerVaultHandler = ({confirm = confirmOwnerVault, launch = launchPinnedOwnerVault}: {
    confirm?: (context: GetContext) => Promise<boolean>; launch?: (stillAllowed: () => boolean) => Promise<boolean>;
} = {}): GetHandler => {
    let busy = false;
    return async context => {
        if (busy || !openOwnerVaultAllowed(context)) return false;
        busy = true;
        try {
            if (!await confirm(context) || !openOwnerVaultAllowed(context)) return false;
            return await launch(() => openOwnerVaultAllowed(context)) && openOwnerVaultAllowed(context);
        } catch {
            return false;
        } finally {
            busy = false;
        }
    };
};

export const agentHubHandlers: Record<string, GetHandler> = {
    agentHubStatus: createAgentHubStatusHandler(),
    agentHubPairCode: createAgentHubPairHandler(),
    agentHubOpenOwnerVault: createAgentHubOwnerVaultHandler(),
};
