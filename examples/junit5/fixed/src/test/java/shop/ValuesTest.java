package shop;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.time.Instant;
import java.util.Set;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

class ValuesTest {
    // region random
    @ParameterizedTest
    @CsvSource({"1, 10", "5, 50", "6, 54", "10, 90"})
    void total(int quantity, int expected) {
        assertEquals(expected, Shop.total(quantity));
    }
    // endregion

    // region unordered
    @Test
    void labels() {
        assertEquals(Set.of("new", "sale"), Shop.labels());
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
