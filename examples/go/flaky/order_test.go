package shop

import "testing"

// region polluter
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

// endregion

// region helper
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

// endregion
