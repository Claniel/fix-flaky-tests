package shop;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.List;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class OrderTest {
    // region polluter
    @AfterEach
    void resetTheShop() {
        Shop.discount = 10;
        Shop.accounts.clear();
    }

    @Test
    void adminCanRaiseTheDiscount() {
        Shop.discount = 50;
        assertEquals(50, Shop.price(100));
    }

    @Test
    void defaultDiscount() {
        assertEquals(90, Shop.price(100));
    }
    // endregion

    // region helper
    @BeforeEach
    void openAccount() {
        Shop.register("ana");
    }

    @Test
    void register() {
        assertEquals(1, Shop.accounts.size());
    }

    @Test
    void newAccountHasNoOrders() {
        assertEquals(List.of(), Shop.accounts.get("ana"));
    }
    // endregion
}
