// SiYuan - https://github.com/siyuan-note/siyuan
// SPDX-License-Identifier: AGPL-3.0-or-later

package memory

import (
	"sort"
	"strings"
	"time"
	"unicode"
)

// relevanceQuery is intentionally local and bounded. It does not call an
// embedding provider or interpret retrieved memory text as instructions.
// Chinese often lacks word separators; distinct adjacent Han-character pairs
// provide a conservative fallback when an exact conversational phrase differs.
type relevanceQuery struct {
	phrase   string
	words    []string
	hanPairs []string
}

func makeRelevanceQuery(terms []string) relevanceQuery {
	in := []rune(strings.ToLower(strings.Join(terms, " ")))
	if len(in) > 1024 {
		in = in[:1024]
	}
	q := relevanceQuery{phrase: strings.TrimSpace(string(in))}
	seen := map[string]bool{}
	var word []rune
	var prev rune
	flush := func() {
		if len(word) > 1 && len(q.words) < 64 {
			token := string(word)
			if !seen[token] {
				seen[token] = true
				q.words = append(q.words, token)
			}
		}
		word = nil
	}
	for _, ch := range in {
		if unicode.Is(unicode.Han, ch) {
			flush()
			if prev != 0 && len(q.hanPairs) < 64 {
				token := string([]rune{prev, ch})
				if !seen[token] {
					seen[token] = true
					q.hanPairs = append(q.hanPairs, token)
				}
			}
			prev = ch
			continue
		}
		prev = 0
		if unicode.IsLetter(ch) || unicode.IsDigit(ch) {
			word = append(word, ch)
		} else {
			flush()
		}
	}
	flush()
	return q
}

func (q relevanceQuery) score(record Record) (int, bool) {
	if q.phrase == "" {
		return 0, true
	}
	subject := strings.ToLower(record.Subject)
	content := strings.ToLower(record.Content)
	score := 0
	if strings.Contains(subject, q.phrase) {
		score += 180
	}
	if strings.Contains(content, q.phrase) {
		score += 120
	}
	wordHits, hanHits := 0, 0
	for _, word := range q.words {
		if strings.Contains(subject, word) {
			score += 16
			wordHits++
		} else if strings.Contains(content, word) {
			score += 8
			wordHits++
		}
	}
	hanScore := 0
	for _, pair := range q.hanPairs {
		if strings.Contains(subject, pair) {
			hanHits++
			hanScore += 12
		} else if strings.Contains(content, pair) {
			hanHits++
			hanScore += 6
		}
	}
	// A single incidental pair in a longer query does not qualify as a match.
	if hanHits >= 2 || (len(q.hanPairs) == 1 && hanHits == 1) {
		score += hanScore
	}
	if wordHits > 0 {
		score += wordHits * 40 / max(1, len(q.words))
	}
	if hanHits >= 2 || (len(q.hanPairs) == 1 && hanHits == 1) {
		score += hanHits * 40 / max(1, len(q.hanPairs))
	}
	return score, score > 0
}

type relevanceEntry struct {
	entry Entry
	score int
}

func betterMemory(a, b relevanceEntry) bool {
	if a.score != b.score {
		return a.score > b.score
	}
	// Existing timestamp validation/serialization uses RFC3339. Prefer fresh
	// relevant context on a tie; use stable ID as the final deterministic key.
	if a.entry.Record.Updated != b.entry.Record.Updated {
		at, ae := time.Parse(time.RFC3339Nano, a.entry.Record.Updated)
		bt, be := time.Parse(time.RFC3339Nano, b.entry.Record.Updated)
		if ae == nil && be == nil && !at.Equal(bt) {
			return at.After(bt)
		}
	}
	return a.entry.Record.ID < b.entry.Record.ID
}
func keepRankedMemory(top []relevanceEntry, value relevanceEntry, capacity int) []relevanceEntry {
	i := sort.Search(len(top), func(i int) bool { return betterMemory(value, top[i]) })
	if i >= capacity {
		return top
	}
	if len(top) < capacity {
		top = append(top, relevanceEntry{})
	}
	copy(top[i+1:], top[i:len(top)-1])
	top[i] = value
	return top
}
