package shop

import (
	"maps"
	"slices"
	"testing"
	"time"
)

// region random
func TestTotal(t *testing.T) {
	for quantity, want := range map[int]int{1: 10, 5: 50, 6: 54, 10: 90} {
		if got := total(quantity); got != want {
			t.Errorf("total(%d) = %d, want %d", quantity, got, want)
		}
	}
}

// endregion

// region unordered
func TestLabels(t *testing.T) {
	got := slices.Sorted(maps.Keys(labels("Shirt new sale big warm red soft blue")))
	if want := []string{"big", "blue", "new", "red", "sale", "soft", "warm"}; !slices.Equal(got, want) {
		t.Fatalf("labels = %q, want %q", got, want)
	}
}

// endregion

// region timezone
func TestReceiptDate(t *testing.T) {
	lateEvening := time.Date(2026, 6, 1, 23, 30, 0, 0, time.UTC)
	if got := receiptDate(lateEvening); got != "2026-06-01" {
		t.Fatalf("receiptDate = %s, want 2026-06-01", got)
	}
}

// endregion
