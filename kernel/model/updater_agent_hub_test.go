package model

import (
	"testing"

	"github.com/siyuan-note/siyuan/kernel/util"
)

func TestAgentHubRejectsUpstreamUpdaterWithoutConfigOrNetwork(t *testing.T) {
	prior := util.AgentHubDistribution
	util.AgentHubDistribution = "1"
	defer func() { util.AgentHubDistribution = prior }()
	if !skipNewVerInstallPkg() {
		t.Fatal("Agent Hub may not install upstream packages")
	}
	if release, err := getUpdateRelease(false); release != nil || err == nil {
		t.Fatal("Agent Hub may not query upstream releases")
	}
	if err := DownloadUpdate("99.99.0"); err == nil {
		t.Fatal("Agent Hub may not download upstream release")
	}
	CheckUpdate(true)
}
