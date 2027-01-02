import * as assert from "node:assert/strict";
import {test} from "node:test";
import {readFileSync} from "node:fs";
import {ModuleKind, ScriptTarget, transpileModule} from "../../testSupport/typescript.mjs";

const load = () => {
    const source = readFileSync(new URL("./agentHubTab.ts", import.meta.url), "utf8");
    // 不加载真实设置、浏览器或保险库。测试实际模块的纯界面与严格元数据收口。
    const exports = {};
    new Function("exports", "require", transpileModule(source, {compilerOptions: {module: ModuleKind.CommonJS,
        target: ScriptTarget.ES2022}}).outputText)(exports, () => ({
        escapeHtmlTextAndAttr: (value: string) => value.replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;"),
    }));
    return exports as typeof import("./agentHubTab");
};

test("Agent Hub renderer accepts counts only, fails closed on unknown fields or invalid count", () => {
    const {parseAgentHubCounts} = load();
    const counts = {keyCount: 2, versionCount: 3, browserCollections: 1, browserLinks: 0, browserRecords: 0};
    assert.deepEqual(parseAgentHubCounts({available: true, ...counts}), counts);
    for (const value of [null, {available: false}, {...counts}, {available: true, ...counts, secret: "synthetic-secret"},
        {available: true, ...counts, keyCount: -1}, {available: true, ...counts, keyCount: 4},
        {available: true, ...counts, browserRecords: "0"}, {available: true, ...counts, browserLinks: NaN}]) {
        assert.equal(parseAgentHubCounts(value), null);
    }
});

test("Agent Hub initial markup never shows an unconfirmed count or a credential field", () => {
    const {genAgentHubHTML} = load();
    const languages = JSON.parse(readFileSync(new URL("../../../appearance/langs/zh-CN.json", import.meta.url), "utf8")) as ILanguages;
    const html = genAgentHubHTML(languages, true, false);
    assert.equal((html.match(/data-agent-hub-count="[A-Za-z]+">—/g) ?? []).length, 5);
    assert.match(html, /Agent Hub/);
    assert.match(html, /VaultFill/);
    assert.match(html, /浏览器连接/);
    assert.match(html, /知识查找/);
    assert.match(html, /AI 记忆/);
    assert.match(html, /安全凭据/);
    assert.match(html, /高级选项/);
    assert.match(html, /长期记忆/);
    assert.match(html, /语义搜索/);
    assert.doesNotMatch(html, /<input|textarea|type="password"|contenteditable|secret:\/\//i);
});


test("daily actions are visible and sensitive diagnostics are disclosed only on request", () => {
    const {genAgentHubHTML} = load();
    const lang = JSON.parse(readFileSync(new URL("../../../appearance/langs/zh-CN.json", import.meta.url), "utf8")) as ILanguages;
    const html = genAgentHubHTML(lang, true, true);
    const advancedIndex = html.indexOf('<details class="agent-hub__advanced">');
    assert.ok(advancedIndex > 0);
    const daily = html.slice(0, advancedIndex), advanced = html.slice(advancedIndex);
    assert.doesNotMatch(daily, /data-agent-hub-count|data-agent-hub-status|action="pair-reuse"|action="refresh"|语义搜索/);
    for (const action of ["search", "memory", "owner-vault", "pair-new"]) {
        assert.ok(daily.includes('data-agent-hub-action="'+action+'"'));
    }
    assert.match(daily, /data-agent-hub-unavailable[^>]+hidden/);
    assert.match(advanced, /data-agent-hub-action="pair-reuse" disabled/);
    assert.match(advanced, /data-agent-hub-action="refresh"/);
    assert.equal((html.match(/<details/g) || []).length, 1);
    assert.doesNotMatch(genAgentHubHTML(lang, false, false, false).slice(0, advancedIndex), /data-agent-hub-action="memory"[^>]*>管理/);
    assert.match(genAgentHubHTML(lang, false, false, false), /data-agent-hub-action="memory"[^>]* disabled/);
    // Files for other supported locales keep their existing translated controls,
    // with English fallback for new wording rather than undefined strings.
    const ja = JSON.parse(readFileSync(new URL("../../../appearance/langs/ja.json", import.meta.url), "utf8")) as ILanguages;
    assert.doesNotMatch(genAgentHubHTML(ja, true, false), /undefined|\[object Object\]/);
});


test("renderer only acknowledges a metadata-only successful pairing result", () => {
    const {pairCodeWasCopied} = load();
    assert.equal(pairCodeWasCopied({ok: true, expiresInSeconds: 600}), true);
    for (const value of [{ok: false, expiresInSeconds: 0}, {ok: true, expiresInSeconds: 600, pairCode: "synthetic"},
        {ok: true, expiresInSeconds: 999}, {ok: true, expiresInSeconds: "600"}, null]) assert.equal(pairCodeWasCopied(value), false);
});
