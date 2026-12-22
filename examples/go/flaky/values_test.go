package shop

import (
	"strings"
	"testing"
	"time"
)

// region random
func TestTotal(t *testing.T) {
	quantity := randomQuantity()
	if got := total(quantity); got != quantity*10 {
		t.Fatalf("total(%d) = %d, want %d", quantity, got, quantity*10)
	}
}

// endregion

// region unordered
func TestLabels(t *testing.T) {
	var words []string
	for word := range labels("Shirt new sale big warm red soft blue") {
		words = append(words, word)
	}
	if got := strings.Join(words, ", "); got != "new, sale, big, warm, red, soft, blue" {
		t.Fatalf("labels = %q, want the words in order", got)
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
