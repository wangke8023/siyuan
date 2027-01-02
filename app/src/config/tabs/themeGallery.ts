import {escapeHtmlTextAndAttr as escapeHtml} from "../../util/escape";

const galleryThemes = {
    light: ["daylight", "hub-linen", "hub-glacier"],
    dark: ["midnight", "hub-nocturne", "hub-forest"],
} as const;

type ThemeMode = keyof typeof galleryThemes;
type ThemeKey = "themeLight" | "themeDark";
type ThemeInfo = Pick<Config.IAppearanceTheme, "name" | "label">;
type ThemeConfig = Pick<Config.IAppearance, "themeLight" | "themeDark" | "lightThemes" | "darkThemes">;

const groups: {mode: ThemeMode; key: ThemeKey; list: "lightThemes" | "darkThemes"}[] = [
    {mode: "light", key: "themeLight", list: "lightThemes"},
    {mode: "dark", key: "themeDark", list: "darkThemes"},
];

export const hasThemeGallery = (config: ThemeConfig) => groups.every(group =>
    galleryThemes[group.mode].every(name => config[group.list]?.some(theme => theme.name === name)));

const labelOf = (theme: ThemeInfo) => theme.label.replace(new RegExp(` \\(${theme.name}\\)$`), "");

const preview = `<span class="theme-gallery__preview" aria-hidden="true">
    <span class="theme-gallery__side">
        <span class="theme-gallery__line theme-gallery__line--accent"></span>
        <span class="theme-gallery__line"></span>
        <span class="theme-gallery__line theme-gallery__line--short"></span>
    </span>
    <span class="theme-gallery__doc">
        <span class="theme-gallery__line theme-gallery__line--accent theme-gallery__line--short"></span>
        <span class="theme-gallery__line"></span>
        <span class="theme-gallery__line theme-gallery__line--short"></span>
        <span class="theme-gallery__line"></span>
    </span>
</span>`;

// 仅显示内核声明为可用的六套内置主题；第三方主题仍由原选择器管理。
export const genThemeGalleryHtml = (config: ThemeConfig, lang: ILanguages, readonly: boolean) => {
    if (!hasThemeGallery(config)) return "";
    return `<section class="theme-gallery">${groups.map(({mode, key, list}) => {
        const title = lang[mode === "light" ? "theme11" : "theme12"];
        return `<section aria-label="${escapeHtml(title)}">
            <h3 class="theme-gallery__mode">${escapeHtml(title)}</h3>
            <div class="theme-gallery__row">${galleryThemes[mode].map(name => {
                const label = labelOf(config[list].find(theme => theme.name === name));
                return `<button type="button" class="theme-gallery__card" data-theme-name="${name}" data-theme-key="${key}"
                    aria-pressed="${config[key] === name}"${readonly ? " disabled" : ""}>
                    ${preview}<span class="theme-gallery__title">${escapeHtml(label)}
                    <svg aria-hidden="true"><use xlink:href="#iconCheck"></use></svg></span>
                </button>`;
            }).join("")}</div>
        </section>`;
    }).join("")}</section>`;
};

export const syncThemeGallery = (root: ParentNode, config: ThemeConfig) => {
    root.querySelectorAll<HTMLButtonElement>(".theme-gallery__card").forEach(card => {
        const key = card.dataset.themeKey as ThemeKey;
        card.setAttribute("aria-pressed", String(config[key] === card.dataset.themeName));
    });
};

export const mountThemeGallery = (
    root: HTMLElement,
    current: () => ThemeConfig,
    isReadonly: () => boolean,
    save: (key: ThemeKey, name: string) => Promise<void>,
) => {
    const gallery = root.querySelector<HTMLElement>(".theme-gallery");
    if (!gallery) return;
    let busy = false;
    gallery.addEventListener("click", async event => {
        const card = (event.target as HTMLElement).closest<HTMLButtonElement>(".theme-gallery__card");
        if (!card || !gallery.contains(card) || busy || isReadonly() || card.disabled) return;
        const group = groups.find(item => item.key === card.dataset.themeKey);
        const name = card.dataset.themeName;
        if (!group || !galleryThemes[group.mode].some(theme => theme === name) ||
            !current()[group.list]?.some(theme => theme.name === name) || current()[group.key] === name) return;
        busy = true;
        gallery.setAttribute("aria-busy", "true");
        // 不禁用当前聚焦的按钮，避免保存期间键盘焦点丢失；并发点击由 busy 拦截。
        try {
            await save(group.key, name);
        } catch {
            // 保存失败时依据内核已确认值还原；统一配置保存流程负责错误提示。
        } finally {
            busy = false;
            if (gallery.isConnected) {
                gallery.removeAttribute("aria-busy");
                syncThemeGallery(gallery, current());
                // 旧主题下拉框与视觉卡片同为入口，始终反映已确认配置。
                root.querySelectorAll<HTMLSelectElement>("select[id='appearance.themeLight'], select[id='appearance.themeDark']").forEach(select => {
                    const key = select.id.endsWith("themeLight") ? "themeLight" : "themeDark";
                    select.value = current()[key];
                });
            }
        }
    });
};
