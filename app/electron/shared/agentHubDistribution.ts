// 独立分发版隔离启动目录，不抢占上游思源的工作空间、单实例锁或系统协议。
import * as fs from "node:fs";
import * as path from "node:path";
import {getArgFrom} from "./argv";

const AGENT_HUB_PRODUCT = "SiYuan Agent Hub";
const AGENT_HUB_BUNDLE_ID = "org.siyuan.agenthub.desktop";
const AGENT_HUB_ISOLATED_ARG = "--agent-hub-isolated-root";

type AgentHubDistributionPaths = {homeDir: string; userDataDir: string; isolated: boolean};

// 验收入口只接受系统临时目录下、当前用户独占的真实目录；不允许将主应用或用户数据目录当作测试环境。
const resolveAgentHubDistribution = (name: string, packaged: boolean, appData: string,
    argv: string[], temporary: string): AgentHubDistributionPaths | undefined => {
    const explicit = getArgFrom(argv, AGENT_HUB_ISOLATED_ARG);
    if (name === AGENT_HUB_PRODUCT && !packaged) {
        throw new Error("Agent Hub requires a correctly packaged independent executable");
    }
    if (name !== AGENT_HUB_PRODUCT) {
        if (explicit !== undefined) throw new Error("Agent Hub isolated root requires its packaged distribution");
        return undefined;
    }
    let root = path.join(appData, "SiYuan-AgentHub");
    if (explicit !== undefined) {
        if (!path.isAbsolute(explicit)) throw new Error("Agent Hub isolated root must be absolute");
        root = fs.realpathSync(explicit);
        const st = fs.lstatSync(explicit);
        if (!st.isDirectory() || st.isSymbolicLink() || (st.mode & 0o777) !== 0o700 || st.uid !== process.getuid?.() ||
            path.dirname(root) !== fs.realpathSync(temporary) || !path.basename(root).startsWith("siyuan-agenthub-qa-")) {
            throw new Error("Agent Hub isolated root is not an owner-only temporary fixture directory");
        }
    } else {
        fs.mkdirSync(root, {recursive: true, mode: 0o700});
        const st = fs.lstatSync(root);
        if (!st.isDirectory() || st.isSymbolicLink() || (st.mode & 0o777) !== 0o700 || (process.getuid && st.uid !== process.getuid())) {
            throw new Error("Agent Hub data root is not a local owner directory");
        }
    }
    const homeDir = path.join(root, "KernelHome");
    const userDataDir = path.join(root, "Electron");
    for (const folder of [homeDir, userDataDir]) {
        fs.mkdirSync(folder, {mode: 0o700, recursive: true});
        const st = fs.lstatSync(folder);
        if (!st.isDirectory() || st.isSymbolicLink() || (st.mode & 0o777) !== 0o700 || (process.getuid && st.uid !== process.getuid())) {
            throw new Error("Agent Hub profile is not an owner-only directory");
        }
    }
    return {homeDir, userDataDir, isolated: explicit !== undefined};
};

export {AGENT_HUB_PRODUCT, AGENT_HUB_BUNDLE_ID, AGENT_HUB_ISOLATED_ARG, resolveAgentHubDistribution};
