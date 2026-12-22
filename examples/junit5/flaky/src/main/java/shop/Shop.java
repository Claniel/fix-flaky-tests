package shop;

import java.io.IOException;
import java.io.PrintWriter;
import java.lang.management.ManagementFactory;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ThreadLocalRandom;

/** A tiny shop, just enough code to have something to test. */
public final class Shop {
    static int discount = 10;
    static final Map<String, List<String>> accounts = new HashMap<>();

    static int price(int amount) {
        return amount * (100 - discount) / 100;
    }

    static void register(String name) {
        accounts.put(name, new ArrayList<>());
    }

    /** Six or more pieces get ten percent off. */
    static int total(int quantity) {
        return quantity >= 6 ? quantity * 9 : quantity * 10;
    }

    static int randomQuantity() {
        return ThreadLocalRandom.current().nextInt(1, 11);
    }

    static Set<String> labels() {
        return Set.of("new", "sale");
    }

    // region timezone
    static LocalDate receiptDate(Instant time) {
        return LocalDate.ofInstant(time, ZoneId.systemDefault());
    }
    // endregion

    static LocalDate receiptDateUtc(Instant time) {
        return LocalDate.ofInstant(time, ZoneOffset.UTC);
    }

    /** Makes a picture in the background, which needs about 200 ms of CPU time. */
    static CompletableFuture<String> makeThumbnail() {
        return CompletableFuture.supplyAsync(() -> {
            var threads = ManagementFactory.getThreadMXBean();
            long start = threads.getCurrentThreadCpuTime();
            while (threads.getCurrentThreadCpuTime() - start < 200_000_000L) {
                Thread.onSpinWait();
            }
            return "ready";
        });
    }

    static void exportOrders(Path path, int count) throws IOException, InterruptedException {
        try (PrintWriter out = new PrintWriter(Files.newBufferedWriter(path))) {
            for (int i = 0; i < count; i++) {
                out.println(i);
                out.flush();
                Thread.sleep(25);
            }
        }
    }

    static ServerSocket serve(int port) throws IOException {
        return new ServerSocket(port, 50, InetAddress.getLoopbackAddress());
    }

    private Shop() {
    }
}
