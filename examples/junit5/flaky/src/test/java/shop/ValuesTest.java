package shop;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.time.Instant;
import org.junit.jupiter.api.Test;

class ValuesTest {
    // region random
    @Test
    void total() {
        int quantity = Shop.randomQuantity();
        assertEquals(quantity * 10, Shop.total(quantity));
    }
    // endregion

    // region unordered
    @Test
    void labels() {
        assertEquals("new, sale", String.join(", ", Shop.labels()));
    }
    // endregion

    // region timezone
    @Test
    void receiptDate() {
        Instant lateEvening = Instant.parse("2026-06-01T23:30:00Z");
        assertEquals("2026-06-01", Shop.receiptDate(lateEvening).toString());
    }
    // endregion
}
