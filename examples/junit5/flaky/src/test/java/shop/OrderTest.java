package shop;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.List;
import org.junit.jupiter.api.Test;

class OrderTest {
    // region polluter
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
    @Test
    void register() {
        Shop.register("ana");
        assertEquals(1, Shop.accounts.size());
    }

    @Test
    void newAccountHasNoOrders() {
        assertEquals(List.of(), Shop.accounts.get("ana"));
    }
    // endregion
}
