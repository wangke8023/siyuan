import * as assert from "node:assert/strict";
import {test} from "node:test";
import {agentHubStatusAllowed, createAgentHubOwnerVaultHandler, createAgentHubPairHandler, createAgentHubStatusHandler, parseAgentHubPairResult, parseAgentHubStatus} from "./agentHub";
import {paths} from "../shared/runtime";
import type {GetHandler} from "./getContract";
type GetContext = Parameters<GetHandler>[0];

const fixture = {
    ok: true, plaintext_output: false, key_count: 2, version_count: 4,
    browser_collections: 1, browser_links: 2, browser_records: 3,
};
const counts = {available: true, keyCount: 2, versionCount: 4, browserCollections: 1, browserLinks: 2, browserRecords: 3} as const;
const unavailable = {available: false};

const context = (url = "http://127.0.0.1:65000/stage/build/app/"): GetContext => ({
    data: {cmd: "agentHubStatus"}, isMainFrame: true, initialized: true, remoteSender: false,
    kernelTarget: {origin: "http://127.0.0.1:65000", mode: "local", ownsKernel: true, port: "65000"},
    window: {isDestroyed: () => false}, event: {sender: {getURL: () => url}},
} as unknown as GetContext);

test("native status accepts exact aggregate schema and excludes all unexpected fields", () => {
    assert.deepEqual(parseAgentHubStatus(JSON.stringify(fixture)), counts);
    assert.deepEqual(parseAgentHubStatus(JSON.stringify({...fixture, key_count: 0, version_count: 0})), {...counts, keyCount: 0, versionCount: 0});
    for (const payload of [
        {...fixture, plaintext_output: true}, {...fixture, plaintext_output: undefined},
        {...fixture, key_count: -1}, {...fixture, key_count: 8}, {...fixture, key_count: "2"},
        {...fixture, browser_records: 3.1}, {...fixture, browser_links: 1e20},
        {...fixture, unexpected: "synthetic-not-a-real-secret"}, {...fixture, ok: false},
        {...fixture, browser_records: undefined}, null, [fixture],
    ]) assert.deepEqual(parseAgentHubStatus(JSON.stringify(payload)), unavailable);
    assert.deepEqual(parseAgentHubStatus("invalid output"), unavailable);
    assert.deepEqual(parseAgentHubStatus("x".repeat(8193)), unavailable);
});

test("only the registered local application's top frame may read status", () => {
    assert.equal(agentHubStatusAllowed(context()), true);
    assert.equal(agentHubStatusAllowed({...context(), initialized: false}), false);
    assert.equal(agentHubStatusAllowed({...context(), isMainFrame: false}), false);
    assert.equal(agentHubStatusAllowed({...context(), window: undefined}), false);
    assert.equal(agentHubStatusAllowed({...context(), kernelTarget: undefined}), false);
    assert.equal(agentHubStatusAllowed({...context(), kernelTarget: {...context().kernelTarget!, mode: "remote"}}), false);
    assert.equal(agentHubStatusAllowed(context("https://example.invalid/stage/build/app/")), false);
    assert.equal(agentHubStatusAllowed(context("http://127.0.0.1:65001/stage/build/app/")), false);
    assert.equal(agentHubStatusAllowed(context("http://127.0.0.1:65000/stage/build/desktop/")), false);
    assert.equal(agentHubStatusAllowed(context("http://127.0.0.1:65000/stage/build/app/settings.html")), false);
    assert.equal(agentHubStatusAllowed({...context("http://127.0.0.1:65000/stage/build/app/settings.html?settingsWindowToken=synthetic"), initialized: false}), true);
    assert.equal(agentHubStatusAllowed({...context(), data: {cmd: "agentHubStatus", path: "/tmp/forbidden"}}), false);
    assert.equal(agentHubStatusAllowed({...context(), data: {cmd: "agentHubStatus", args: ["get", "forbidden"]}}), false);
});

test("denied, navigated and failed requests never disclose metadata; concurrent reads coalesce", async () => {
    let count = 0;
    let finish!: () => void;
    const handler = createAgentHubStatusHandler(async () => {
        count++;
        await new Promise<void>(resolve => { finish = resolve; });
        return counts;
    });
    assert.deepEqual(await handler({...context(), isMainFrame: false}), unavailable);
    assert.equal(count, 0);
    let url = "http://127.0.0.1:65000/stage/build/app/";
    const stale = context();
    stale.event.sender.getURL = () => url;
    const first = handler(stale);
    const second = handler(context());
    await Promise.resolve();
    assert.equal(count, 1);
    url = "https://example.invalid/";
    finish();
    assert.deepEqual(await first, unavailable);
    assert.deepEqual(await second, counts);
    const failing = createAgentHubStatusHandler(async () => { throw new Error("synthetic forbidden output"); });
    assert.deepEqual(await failing(context()), unavailable);
});

const pairRequest = (reuse: boolean): GetContext => ({...context(), data: {cmd: "agentHubPairCode", reuse}});
const noPair = {ok: false, expiresInSeconds: 0};
const copied = {ok: true, expiresInSeconds: 600};
const pairFixture = {ok: true, collection_id: "synthetic-collection", pair_code: "copied_to_clipboard", expires_in_seconds: 600};

test("pairing output is projected to confirmation and expiry only", () => {
    assert.deepEqual(parseAgentHubPairResult(JSON.stringify(pairFixture)), copied);
    for (const value of [{...pairFixture, pair_code: "synthetic-raw-pair-code"}, {...pairFixture, expires_in_seconds: 601},
        {...pairFixture, extra: "synthetic-secret"}, {...pairFixture, ok: false}, {...pairFixture, collection_id: ""}, null]) {
        assert.deepEqual(parseAgentHubPairResult(JSON.stringify(value)), noPair);
    }
});

test("pairing requires explicit native confirmation, refuses ambiguous reuse and serializes requests", async () => {
    let collections = 1, approved = false, confirmations = 0, notices = 0, readCount = 0;
    const calls: boolean[] = [];
    const handler = createAgentHubPairHandler({
        read: async () => { readCount++; return {...counts, browserCollections: collections}; },
        confirm: async () => { confirmations++; return approved; },
        notice: async () => { notices++; },
        run: async reuse => { calls.push(reuse); return copied; },
    });
    assert.deepEqual(await handler({...pairRequest(false), data: {cmd: "agentHubPairCode", reuse: false, args: ["get"]}}), noPair);
    assert.deepEqual(await handler({...pairRequest(false), isMainFrame: false}), noPair);
    assert.deepEqual(await handler({...pairRequest(false), kernelTarget: {...context().kernelTarget!, mode: "remote"}}), noPair);
    assert.equal(readCount, 0);
    assert.deepEqual(await handler(pairRequest(false)), noPair);
    assert.equal(confirmations, 1);
    assert.deepEqual(calls, []);
    approved = true;
    collections = 2;
    assert.deepEqual(await handler(pairRequest(true)), noPair);
    collections = 0;
    assert.deepEqual(await handler(pairRequest(true)), noPair);
    assert.equal(notices, 2);
    assert.equal(confirmations, 1);
    assert.deepEqual(await handler(pairRequest(false)), copied);
    collections = 1;
    assert.deepEqual(await handler(pairRequest(true)), copied);
    assert.deepEqual(calls, [false, true]);
    let resume!: (value: boolean) => void;
    let pendingConfirmations = 0;
    const serial = createAgentHubPairHandler({read: async () => counts,
        confirm: async () => { pendingConfirmations++; return new Promise<boolean>(resolve => { resume = resolve; }); },
        run: async reuse => { calls.push(reuse); return copied; }, notice: async () => {},
    });
    let url = "http://127.0.0.1:65000/stage/build/app/";
    const stale = pairRequest(false);
    stale.event.sender.getURL = () => url;
    const pending = serial(stale);
    await Promise.resolve();
    assert.equal(pendingConfirmations, 1);
    assert.deepEqual(await serial(pairRequest(false)), noPair);
    url = "https://example.invalid/";
    resume(true);
    assert.deepEqual(await pending, noPair);
    assert.deepEqual(calls, [false, true]);
});

test("owner-vault native launcher requires a current local top-level context and confirmation", async () => {
    let launched = 0;
    let confirmed = 0;
    const request = {...context(), data: {cmd: "agentHubOpenOwnerVault"}};
    const handler = createAgentHubOwnerVaultHandler({confirm: async () => {confirmed++;return true;}, launch: async () => {launched++;return true;}});
    assert.equal(await handler({...request, data: {...request.data, path: "/tmp/forbidden"}}), false);
    assert.equal(await handler({...request, isMainFrame: false}), false);
    assert.equal(await handler({...request, kernelTarget: {...request.kernelTarget!, mode: "remote"}}), false);
    assert.equal(confirmed, 0);
    assert.equal(await handler(request), true);
    assert.equal(confirmed, 1);
    assert.equal(launched, 1);
    assert.equal(await createAgentHubOwnerVaultHandler({confirm: async () => false, launch: async () => {launched++;return true;}})(request), false);
    assert.equal(launched, 1);
    const changed = {...request};
    assert.equal(await createAgentHubOwnerVaultHandler({confirm: async () => {changed.isMainFrame = false;return true;},
        launch: async () => {launched++;return true;}})(changed), false);
    assert.equal(launched, 1);
});

// 独立验收实例绝不接触默认真实保险库，即使请求来自本地已登记页面。
test("isolated packaged profile rejects real vault IPC before reading or confirming", async () => {
    const previous = paths.agentHubIsolated;
    paths.agentHubIsolated = true;
    let reads = 0;
    let confirms = 0;
    try {
        const handler = createAgentHubStatusHandler(async () => { reads++; return counts; });
        assert.deepEqual(await handler(context()), unavailable);
        assert.equal(await createAgentHubOwnerVaultHandler({confirm: async () => { confirms++; return true; }})(
            {...context(), data: {cmd: "agentHubOpenOwnerVault"}}), false);
        assert.equal(reads, 0);
        assert.equal(confirms, 0);
    } finally { paths.agentHubIsolated = previous; }
});
