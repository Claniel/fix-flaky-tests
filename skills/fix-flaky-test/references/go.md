# Flaky tests in Go: before and after

The code comes from
[examples/go](https://github.com/Claniel/fix-flaky-tests/tree/main/examples/go).

Always start with `go test -race -count=20 -shuffle=on ./pkg`. If the race
detector reports something, fix that first. `-count=1` or more is needed,
otherwise Go prints cached results.

## Another test changes a package variable

Before:

<!-- snippet: examples/go/flaky/order_test.go polluter -->
```go
func TestAdminCanRaiseTheDiscount(t *testing.T) {
    discount = 50
    if got := price(100); got != 50 {
        t.Fatalf("price(100) = %d, want 50", got)
    }
}

func TestDefaultDiscount(t *testing.T) {
    if got := price(100); got != 90 {
        t.Fatalf("price(100) = %d, want 90", got)
    }
}
```

After. `t.Cleanup` runs when the test ends, also after `t.Fatal`:

<!-- snippet: examples/go/fixed/order_test.go polluter -->
```go
func setDiscount(t *testing.T, percent int) {
    t.Helper()
    old := discount
    discount = percent
    t.Cleanup(func() { discount = old }) // also runs when the test fails
}

func TestAdminCanRaiseTheDiscount(t *testing.T) {
    setDiscount(t, 50)
    if got := price(100); got != 50 {
        t.Fatalf("price(100) = %d, want 50", got)
    }
}

func TestDefaultDiscount(t *testing.T) {
    if got := price(100); got != 90 {
        t.Fatalf("price(100) = %d, want 90", got)
    }
}
```

`t.Setenv` and `t.Chdir` do the same for environment variables and the working
folder. Both refuse to work in parallel tests, and that is a good sign.

## The test needs another test to run first

Before:

<!-- snippet: examples/go/flaky/order_test.go helper -->
```go
func TestRegister(t *testing.T) {
    register("ana")
    if len(accounts) != 1 {
        t.Fatalf("%d accounts, want 1", len(accounts))
    }
}

func TestNewAccountHasNoOrders(t *testing.T) {
    orders, found := accounts["ana"]
    if !found || len(orders) != 0 {
        t.Fatalf("found = %v, %d orders, want an empty account", found, len(orders))
    }
}
```

After:

<!-- snippet: examples/go/fixed/order_test.go helper -->
```go
func newAccount(t *testing.T, name string) {
    t.Helper()
    register(name)
    t.Cleanup(func() { delete(accounts, name) })
}

func TestRegister(t *testing.T) {
    newAccount(t, "ana")
    if len(accounts) != 1 {
        t.Fatalf("%d accounts, want 1", len(accounts))
    }
}

func TestNewAccountHasNoOrders(t *testing.T) {
    newAccount(t, "ana")
    orders, found := accounts["ana"]
    if !found || len(orders) != 0 {
        t.Fatalf("found = %v, %d orders, want an empty account", found, len(orders))
    }
}
```

## Random data

Before:

<!-- snippet: examples/go/flaky/values_test.go random -->
```go
func TestTotal(t *testing.T) {
    quantity := randomQuantity()
    if got := total(quantity); got != quantity*10 {
        t.Fatalf("total(%d) = %d, want %d", quantity, got, quantity*10)
    }
}
```

After:

<!-- snippet: examples/go/fixed/values_test.go random -->
```go
func TestTotal(t *testing.T) {
    for quantity, want := range map[int]int{1: 10, 5: 50, 6: 54, 10: 90} {
        if got := total(quantity); got != want {
            t.Errorf("total(%d) = %d, want %d", quantity, got, want)
        }
    }
}
```

For many values use fuzzing (`func FuzzTotal(f *testing.F)`). Go stores a failing
input in `testdata/fuzz` and repeats it in every later run.

## Order of a map

Go changes the order of `range` over a map on purpose in every loop.

Before:

<!-- snippet: examples/go/flaky/values_test.go unordered -->
```go
func TestLabels(t *testing.T) {
    var words []string
    for word := range labels("Shirt new sale big warm red soft blue") {
        words = append(words, word)
    }
    if got := strings.Join(words, ", "); got != "new, sale, big, warm, red, soft, blue" {
        t.Fatalf("labels = %q, want the words in order", got)
    }
}
```

After:

<!-- snippet: examples/go/fixed/values_test.go unordered -->
```go
func TestLabels(t *testing.T) {
    got := slices.Sorted(maps.Keys(labels("Shirt new sale big warm red soft blue")))
    if want := []string{"big", "blue", "new", "red", "sale", "soft", "warm"}; !slices.Equal(got, want) {
        t.Fatalf("labels = %q, want %q", got, want)
    }
}
```

`fmt.Println(m)` and `json.Marshal(m)` sort the keys, a loop does not.

## Time zone

The test was right, the code was wrong. Before:

<!-- snippet: examples/go/flaky/shop.go timezone -->
```go
func receiptDate(t time.Time) string { return t.Local().Format("2006-01-02") }
```

After:

<!-- snippet: examples/go/fixed/shop.go timezone -->
```go
func receiptDate(t time.Time) string { return t.UTC().Format("2006-01-02") }
```

For the current time, pass a `now func() time.Time` in.

## Timing

Before:

<!-- snippet: examples/go/flaky/shared_test.go timing -->
```go
func TestThumbnailIsReady(t *testing.T) {
    thumbnail := newThumbnail()
    time.Sleep(150 * time.Millisecond)
    if !thumbnail.ready.Load() {
        t.Fatal("thumbnail is not ready")
    }
}
```

After:

<!-- snippet: examples/go/fixed/shared_test.go timing -->
```go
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
```

For code that sleeps, retries or has timeouts, use `testing/synctest` (Go 1.25
and newer). Inside `synctest.Test` the clock is not real: it jumps forward when
all goroutines wait, so a pause of one hour takes no time, and
`synctest.Wait()` returns when all other goroutines are blocked.

```go
func TestCacheExpires(t *testing.T) {
    synctest.Test(t, func(t *testing.T) {
        cache := NewCache(time.Hour)
        cache.Put("a", 1)
        time.Sleep(time.Hour + time.Second) // returns at once
        synctest.Wait()
        if _, found := cache.Get("a"); found {
            t.Fatal("still there after one hour")
        }
    })
}
```

Never call `t.Fatal` from another goroutine. Send the error over a channel.

## Fixed port and shared file

Go tests several packages at the same time, so two packages can meet at one
port even when no test uses `t.Parallel`.

Before:

<!-- snippet: examples/go/flaky/shared_test.go port -->
```go
func TestServerStarts(t *testing.T) {
    server, err := serve("127.0.0.1:18767")
    if err != nil {
        t.Fatal(err)
    }
    defer server.Close()
    time.Sleep(400 * time.Millisecond) // stands for a few real requests
}
```

<!-- snippet: examples/go/flaky/shared_test.go file -->
```go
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
```

After:

<!-- snippet: examples/go/fixed/shared_test.go port -->
```go
func TestServerStarts(t *testing.T) {
    server, err := serve("127.0.0.1:0") // the system picks a free port
    if err != nil {
        t.Fatal(err)
    }
    defer server.Close()
    time.Sleep(400 * time.Millisecond)
}
```

<!-- snippet: examples/go/fixed/shared_test.go file -->
```go
func TestExport(t *testing.T) {
    path := filepath.Join(t.TempDir(), "orders-export.csv") // new for every test
    if err := exportOrders(path, 40); err != nil {
        t.Fatal(err)
    }
    if n, err := countLines(path); err != nil || n != 40 {
        t.Fatalf("%d lines, error %v, want 40 lines", n, err)
    }
}
```

## Network

Before:

<!-- snippet: examples/go/flaky/shared_test.go network -->
```go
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
```

After:

<!-- snippet: examples/go/fixed/shared_test.go network -->
```go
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
```
