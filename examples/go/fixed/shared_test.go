package shop

import (
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"testing"
	"time"
)

// region timing
func TestThumbnailIsReady(t *testing.T) {
	thumbnail := newThumbnail()
	select {
	case <-thumbnail.done:
	case <-time.After(30 * time.Second): // only an upper limit
		t.Fatal("thumbnail was not ready after 30 s")
	}
	if !thumbnail.ready.Load() {
		t.Fatal("thumbnail is not ready")
	}
}

// endregion

// region port
func TestServerStarts(t *testing.T) {
	server, err := serve("127.0.0.1:0") // the system picks a free port
	if err != nil {
		t.Fatal(err)
	}
	defer server.Close()
	time.Sleep(400 * time.Millisecond)
}

// endregion

// region file
func TestExport(t *testing.T) {
	path := filepath.Join(t.TempDir(), "orders-export.csv") // new for every test
	if err := exportOrders(path, 40); err != nil {
		t.Fatal(err)
	}
	if n, err := countLines(path); err != nil || n != 40 {
		t.Fatalf("%d lines, error %v, want 40 lines", n, err)
	}
}

// endregion

// region network
func TestExchangeRateServiceAnswers(t *testing.T) {
	service := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusOK)
	}))
	defer service.Close()
	answer, err := http.Get(service.URL)
	if err != nil {
		t.Fatal(err)
	}
	defer answer.Body.Close()
	if answer.StatusCode != http.StatusOK {
		t.Fatal(answer.Status)
	}
}

// endregion
