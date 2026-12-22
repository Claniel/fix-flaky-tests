package shop

import (
	"net/http"
	"os"
	"path/filepath"
	"testing"
	"time"
)

// region timing
func TestThumbnailIsReady(t *testing.T) {
	thumbnail := newThumbnail()
	time.Sleep(150 * time.Millisecond)
	if !thumbnail.ready.Load() {
		t.Fatal("thumbnail is not ready")
	}
}

// endregion

// region port
func TestServerStarts(t *testing.T) {
	server, err := serve("127.0.0.1:18767")
	if err != nil {
		t.Fatal(err)
	}
	defer server.Close()
	time.Sleep(400 * time.Millisecond) // stands for a few real requests
}

// endregion

// region file
func TestExport(t *testing.T) {
	path := filepath.Join(os.TempDir(), "orders-export-go.csv")
	if err := exportOrders(path, 40); err != nil {
		t.Fatal(err)
	}
	defer os.Remove(path)
	if n, err := countLines(path); err != nil || n != 40 {
		t.Fatalf("%d lines, error %v, want 40 lines", n, err)
	}
}

// endregion

// region network
func TestExchangeRateServiceAnswers(t *testing.T) {
	answer, err := http.Get("http://example.com")
	if err != nil {
		t.Fatal(err)
	}
	defer answer.Body.Close()
	if answer.StatusCode != http.StatusOK {
		t.Fatal(answer.Status)
	}
}

// endregion
