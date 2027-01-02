// SiYuan - https://github.com/siyuan-note/siyuan
// Copyright (c) 2020-present, b3log.org
// SPDX-License-Identifier: AGPL-3.0-or-later

package util

import (
	"path/filepath"
	"testing"
)

func TestAppearancePackagePaths(t *testing.T) {
	oldAppearance, oldThemes, oldIcons, oldWorking, oldMode := AppearancePath, ThemesPath, IconsPath, WorkingDir, Mode
	t.Cleanup(func() {
		AppearancePath, ThemesPath, IconsPath, WorkingDir, Mode = oldAppearance, oldThemes, oldIcons, oldWorking, oldMode
	})
	root := t.TempDir()
	AppearancePath, WorkingDir = filepath.Join(root, "conf", "appearance"), filepath.Join(root, "app")
	ThemesPath, IconsPath = filepath.Join(root, "data", "themes"), filepath.Join(root, "data", "icons")
	for _, mode := range []string{"prod", "dev"} {
		Mode = mode
		for _, test := range []struct{ kind, name, expected string }{
			{"themes", "daylight", filepath.Join(BuiltInAppearancePath(), "themes", "daylight")},
			{"themes", "MIDNIGHT", filepath.Join(BuiltInAppearancePath(), "themes", "midnight")},
			{"icons", "litheness", filepath.Join(BuiltInAppearancePath(), "icons", "litheness")},
			{"themes", "custom", filepath.Join(ThemesPath, "custom")},
			{"icons", "custom", filepath.Join(IconsPath, "custom")},
			{"plugins", "custom", ""},
			{"themes", "../conf", ""},
			{"themes", `..\conf`, ""},
			{"themes", "C:secret", ""},
			{"themes", "", ""},
		} {
			if actual := AppearancePackagePath(test.kind, test.name); actual != test.expected {
				t.Errorf("%s %s/%s: got %q, want %q", mode, test.kind, test.name, actual, test.expected)
			}
		}
	}
}

func TestAgentHubBuiltInThemePaths(t *testing.T) {
	previous, oldAppearance, oldThemes, oldMode := AgentHubDistribution, AppearancePath, ThemesPath, Mode
	t.Cleanup(func() {
		AgentHubDistribution, AppearancePath, ThemesPath, Mode = previous, oldAppearance, oldThemes, oldMode
	})
	root := t.TempDir()
	AppearancePath, ThemesPath, Mode = filepath.Join(root, "builtin"), filepath.Join(root, "data"), "prod"
	AgentHubDistribution = "1"
	expected := []string{"daylight", "midnight", "hub-linen", "hub-glacier", "hub-nocturne", "hub-forest"}
	names := BuiltInThemeNames()
	if len(names) != len(expected) {
		t.Fatalf("theme count: %v", names)
	}
	for i, name := range expected {
		if names[i] != name || !IsBuiltInTheme(name) || AppearancePackagePath("themes", name) != filepath.Join(AppearancePath, "themes", name) {
			t.Errorf("invalid theme path: %s", name)
		}
	}
	AgentHubDistribution = "0"
	if IsBuiltInTheme("hub-glacier") || AppearancePackagePath("themes", "hub-glacier") != filepath.Join(ThemesPath, "hub-glacier") {
		t.Fatal("ordinary distribution must preserve same-name third-party themes")
	}
}
