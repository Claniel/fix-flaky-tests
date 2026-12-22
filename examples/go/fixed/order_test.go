package shop

import "testing"

// region polluter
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

// endregion

// region helper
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

// endregion
