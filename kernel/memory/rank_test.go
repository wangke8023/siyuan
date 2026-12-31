// SiYuan - https://github.com/siyuan-note/siyuan
// SPDX-License-Identifier: AGPL-3.0-or-later

package memory

import (
	"context"
	"testing"
)

func TestRankedMemoryRelevantScopeAndPagination(t *testing.T) {
	ctx := context.Background()
	s := newTestStore(t)
	put := func(subject, content, scope, kind, op string) Entry {
		r := sample()
		r.Subject = subject
		r.Content = content
		r.Scope = scope
		r.Kind = kind
		r.Sources = []Source{{Kind: "user", ID: op, Revision: "one"}}
		e, err := s.Save(ctx, r, "missing", op)
		if err != nil {
			t.Fatal(err)
		}
		return e
	}
	weak := put("Other", "项目里有现有记录", "workspace", "fact", "weak")
	strong := put("宝宝咳嗽情况", "宝宝最近晚上咳嗽，要留意症状", "workspace", "fact", "strong")
	second := put("睡眠记录", "宝宝咳嗽时夜间睡眠情况", "workspace", "fact", "second")
	put("宝宝晚上咳嗽", "完全匹配仅其他项目", "private-project", "fact", "private")
	pref := put("偏好", "简洁答复", "workspace", "preference", "pref")
	q := SearchOptions{Terms: []string{"宝宝最近晚上咳嗽"}, Scopes: []string{"workspace"}, Ranked: true, Limit: 1}
	first, err := s.Search(ctx, q)
	if err != nil || len(first.Entries) != 1 || first.Entries[0].Record.ID != strong.Record.ID || !first.Incomplete {
		t.Fatalf("unexpected top result %v", err)
	}
	q.Offset = 1
	tail, err := s.Search(ctx, q)
	if err != nil || len(tail.Entries) != 1 || tail.Entries[0].Record.ID != second.Record.ID {
		t.Fatalf("unexpected next result %v", err)
	}
	q.Offset = 2
	end, err := s.Search(ctx, q)
	if err != nil || len(end.Entries) != 0 || end.Incomplete {
		t.Fatalf("unexpected rank tail %v", err)
	}
	baseline, err := s.Search(ctx, SearchOptions{Scopes: []string{"workspace"}, Kinds: []string{"preference", "background"}, Ranked: true, Limit: 1})
	if err != nil || len(baseline.Entries) != 1 || baseline.Entries[0].Record.ID != pref.Record.ID {
		t.Fatalf("baseline filter %v", err)
	}
	_ = weak
}

func TestRelevanceQueryRejectsIncidentalHanPair(t *testing.T) {
	q := makeRelevanceQuery([]string{"项目数据库同步"})
	if _, hit := q.score(Record{Subject: "日常项目", Content: "其他日记"}); hit {
		t.Fatal("one incidental pair must not match")
	}
	if _, hit := q.score(Record{Subject: "数据库同步", Content: "结构更新"}); !hit {
		t.Fatal("relevant phrase not found")
	}
}
