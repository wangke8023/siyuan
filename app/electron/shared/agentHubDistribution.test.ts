import assert from "node:assert/strict";
import {test} from "node:test";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import {AGENT_HUB_ISOLATED_ARG, AGENT_HUB_PRODUCT, resolveAgentHubDistribution} from "./agentHubDistribution";

test("独立发行版在专用目录启动而不复用上游配置", () => {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "agent-hub-profile-unit-"));
    try {
        assert.equal(resolveAgentHubDistribution("SiYuan", true, tmp, [], tmp), undefined);
        assert.throws(() => resolveAgentHubDistribution(AGENT_HUB_PRODUCT, false, tmp, [], tmp));
        const profile = resolveAgentHubDistribution(AGENT_HUB_PRODUCT, true, tmp, [], tmp)!;
        assert.equal(profile.homeDir, path.join(tmp, "SiYuan-AgentHub", "KernelHome"));
        assert.equal(profile.userDataDir, path.join(tmp, "SiYuan-AgentHub", "Electron"));
        assert.equal(profile.isolated, false);
        assert.equal(fs.statSync(profile.homeDir).mode & 0o777, 0o700);
        assert.equal(fs.existsSync(path.join(tmp, ".config", "siyuan")), false);
    } finally { fs.rmSync(tmp, {recursive: true, force: true}); }
});

test("验收只接受私有系统临时目录，拒绝生产目录及符号链接", () => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "siyuan-agenthub-qa-"));
    const unsafe = fs.mkdtempSync(path.join(os.tmpdir(), "ordinary-"));
    const link = path.join(unsafe, "siyuan-agenthub-qa-link");
    try {
        fs.chmodSync(root, 0o700);
        fs.symlinkSync(root, link);
        assert.equal(resolveAgentHubDistribution(AGENT_HUB_PRODUCT, true, unsafe,
            [AGENT_HUB_ISOLATED_ARG + "=" + root], os.tmpdir())?.isolated, true);
        assert.throws(() => resolveAgentHubDistribution("SiYuan", true, unsafe,
            [AGENT_HUB_ISOLATED_ARG + "=" + root], os.tmpdir()));
        assert.throws(() => resolveAgentHubDistribution(AGENT_HUB_PRODUCT, true, unsafe,
            [AGENT_HUB_ISOLATED_ARG + "=" + unsafe], os.tmpdir()));
        assert.throws(() => resolveAgentHubDistribution(AGENT_HUB_PRODUCT, true, unsafe,
            [AGENT_HUB_ISOLATED_ARG + "=" + link], os.tmpdir()));
    } finally { fs.rmSync(root, {recursive: true, force: true}); fs.rmSync(unsafe, {recursive: true, force: true}); }
});
