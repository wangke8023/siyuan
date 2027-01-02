import * as assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {test} from "node:test";
import {compileString} from "sass";
import {browserSources, canRunBrowser, runBrowserCase} from "../../datePicker/test/browser";
import {genThemeGalleryHtml, hasThemeGallery} from "./themeGallery";

const modes = {
    light: ["daylight", "hub-linen", "hub-glacier"],
    dark: ["midnight", "hub-nocturne", "hub-forest"],
};
const char = (value: string) => parseInt(value, 16) / 255;
const luminance = (color: string) => {
    const [r, g, b] = color.replace("#", "").match(/../g).map(char).map(c => c <= .04045 ? c / 12.92 : Math.pow((c + .055) / 1.055, 2.4));
    return .2126 * r + .7152 * g + .0722 * b;
};
const contrast = (a: string, b: string) => {
    const first = luminance(a);
    const second = luminance(b);
    return (Math.max(first, second) + .05) / (Math.min(first, second) + .05);
};
const theme = (name: string) => JSON.parse(readFileSync(`appearance/themes/${name}/theme.json`, "utf8"));
const cfg = {
    themeLight: "daylight", themeDark: "midnight",
    lightThemes: modes.light.map(name => ({name, label: theme(name).displayName["zh-CN"] + " (" + name + ")"})),
    darkThemes: modes.dark.map(name => ({name, label: theme(name).displayName["zh-CN"] + " (" + name + ")"})),
};
const lang = {theme11: "明亮主题", theme12: "暗黑主题"} as ILanguages;
const css = readFileSync("src/assets/scss/business/_theme-gallery.scss", "utf8");

test("six bundled theme palettes match their visual previews and text/interaction contrast", () => {
    const backgrounds = new Set<string>();
    for (const [mode, names] of Object.entries(modes)) for (const name of names) {
        const manifest = theme(name);
        assert.deepEqual(manifest.modes, [mode]);
        assert.deepEqual(manifest.frontends, ["all"]);
        assert.ok(manifest.displayName.default);
        assert.ok(manifest.displayName["zh-CN"]);
        const data = readFileSync(`appearance/themes/${name}/theme.css`, "utf8");
        const value = (key: string) => {
            const match = data.match(new RegExp(`--b3-${key}:\\s*(#[a-fA-F0-9]{6});`));
            assert.ok(match, name + "/" + key);
            return match[1];
        };
        const bg = value("theme-background");
        backgrounds.add(bg);
        for (const [fg, surface] of [
            ["theme-on-background", "theme-background"],
            ["theme-on-surface", "theme-surface"],
            ["theme-on-surface-light", "sidebar-background"],
            ["theme-primary-text", "theme-background"],
            ["theme-on-primary", "button-background"],
            ["button-text-color", "theme-surface"],
            ["theme-on-error", "theme-error"],
        ]) {
            assert.ok(contrast(value(fg), value(surface)) >= 4.5, name + "/" + fg + " contrast");
        }
        const preview = css.match(new RegExp(`\\[data-theme-name="${name}"\\] \\{([\\s\\S]+?)\\}`))[1];
        for (const [key, variable] of [["bg", "theme-background"], ["side", "sidebar-background"], ["line", "theme-surface-lighter"],
            ["muted", "theme-on-surface"], ["accent", "theme-primary"]]) {
            assert.ok(preview.includes(`--theme-preview-${key}: ${value(variable)};`), name + "/" + key);
        }
    }
    assert.equal(backgrounds.size, 6);
});

test("theme gallery only exposes enrolled built-ins and escapes localized labels", () => {
    assert.equal(hasThemeGallery(cfg), true);
    assert.equal(hasThemeGallery({...cfg, darkThemes: []}), false);
    assert.equal(genThemeGalleryHtml({...cfg, darkThemes: []}, lang, false), "");
    const html = genThemeGalleryHtml(cfg, lang, false);
    assert.equal((html.match(/data-theme-name=/g) || []).length, 6);
    assert.equal((html.match(/aria-pressed="true"/g) || []).length, 2);
    assert.ok(html.includes("瓷白"));
    assert.equal(html.includes(" (daylight)"), false);
    const malicious = {...cfg, lightThemes: cfg.lightThemes.map(it => ({...it, label: '<img src=x onerror="window.bad=true">'}))};
    assert.equal(genThemeGalleryHtml(malicious, lang, false).includes("<img"), false);
    assert.equal((genThemeGalleryHtml(cfg, lang, true).match(/ disabled>/g) || []).length, 6);
});

test("gallery commits once, reconciles rejection, reflects external selection and retains focus", {skip: !canRunBrowser}, async () => {
    const sources = browserSources({gallery: "src/config/tabs/themeGallery.ts", escape: "src/util/escape.ts"});
    sources.cfg = JSON.stringify(cfg);
    sources.lang = JSON.stringify(lang);
    const result = await runBrowserCase(async (source, style) => {
        const esc = {}, out = {};
        new Function("exports", source.escape)(esc);
        new Function("exports", "require", source.gallery)(out, () => esc);
        const gallery = out as typeof import("./themeGallery");
        const cfg = JSON.parse(source.cfg);
        const langs = JSON.parse(source.lang);
        const styles = document.createElement("style");
        styles.textContent = style + "body{margin:0;padding:10px;--b3-theme-primary:#0064cc;--b3-focus-color:#0064cc;--b3-border-color:#ccd3da;--b3-theme-background:#fff;--b3-theme-on-background:#222;--b3-theme-on-surface:#555;--b3-border-radius:8px}";
        document.head.append(styles);
        document.body.innerHTML = gallery.genThemeGalleryHtml(cfg, langs, false);
        const writes: string[][] = [];
        let complete: () => void, readonly = false;
        gallery.mountThemeGallery(document.body, () => cfg, () => readonly, (key, name) => {
            writes.push([key,name]);
            return new Promise((resolve,reject) => { complete = () => {
                if (name === "hub-glacier") {reject(new Error("fixture rejection")); return;}
                cfg[key] = name; resolve();
            }; });
        });
        const card = (name: string) => document.querySelector<HTMLButtonElement>(`[data-theme-name="${name}"]`);
        const settled = async () => { await Promise.resolve(); await new Promise(resolve => setTimeout(resolve, 0)); };
        card("hub-linen").focus();
        card("hub-linen").click();
        card("hub-glacier").click(); // same busy save must not enqueue
        complete(); await settled();
        const first = [card("hub-linen").getAttribute("aria-pressed"), document.activeElement === card("hub-linen")];
        card("hub-glacier").click(); complete(); await settled();
        const rejected = [card("hub-linen").getAttribute("aria-pressed"), card("hub-glacier").getAttribute("aria-pressed")];
        cfg.themeDark = "hub-forest"; gallery.syncThemeGallery(document.body,cfg);
        readonly = true; card("hub-nocturne").click(); await settled();
        const row = document.querySelector<HTMLElement>(".theme-gallery__row");
        return JSON.stringify({writes,first,rejected,dark: card("hub-forest").getAttribute("aria-pressed"),
            noOverflow: document.documentElement.scrollWidth === innerWidth,
            columns:getComputedStyle(row).gridTemplateColumns.split(" ").length});
    },sources,compileString(css).css,{show:false,width:320,height:640});
    assert.deepEqual(JSON.parse(result), {writes:[["themeLight","hub-linen"],["themeLight","hub-glacier"]],first:["true",true],
        rejected:["true","false"],dark:"true",noOverflow:true,columns:2});
});
