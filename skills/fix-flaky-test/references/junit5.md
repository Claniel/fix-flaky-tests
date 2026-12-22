# Flaky tests in JUnit 5 and 6: before and after

The code comes from
[examples/junit5](https://github.com/Claniel/fix-flaky-tests/tree/main/examples/junit5).
It is JUnit Jupiter, so it is the same for JUnit 5 and 6.

## Another test changes a static field, or a test needs another one

JUnit makes a new object for every test method, so normal fields are safe.
Static fields, singletons, system properties and the Spring context are not.
The default order is fixed but not obvious, so a new test method can change it.

Before:

<!-- snippet: examples/junit5/flaky/src/test/java/shop/OrderTest.java polluter -->
```java
@Test
void adminCanRaiseTheDiscount() {
    Shop.discount = 50;
    assertEquals(50, Shop.price(100));
}

@Test
void defaultDiscount() {
    assertEquals(90, Shop.price(100));
}
```

<!-- snippet: examples/junit5/flaky/src/test/java/shop/OrderTest.java helper -->
```java
@Test
void register() {
    Shop.register("ana");
    assertEquals(1, Shop.accounts.size());
}

@Test
void newAccountHasNoOrders() {
    assertEquals(List.of(), Shop.accounts.get("ana"));
}
```

After:

<!-- snippet: examples/junit5/fixed/src/test/java/shop/OrderTest.java polluter -->
```java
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
```

<!-- snippet: examples/junit5/fixed/src/test/java/shop/OrderTest.java helper -->
```java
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
```

`@TestMethodOrder` with `@Order` is for documentation and long scenarios, not a
fix for shared state. To find such tests early, set a random order in
`src/test/resources/junit-platform.properties`:

```properties
junit.jupiter.testmethod.order.default=org.junit.jupiter.api.MethodOrderer$Random
junit.jupiter.testclass.order.default=org.junit.jupiter.api.ClassOrderer$Random
```

Also set `junit.jupiter.execution.order.random.seed` to a number that changes, for
example the number of the CI run, and print it. The same number gives the same
order again.

## Random data

Before:

<!-- snippet: examples/junit5/flaky/src/test/java/shop/ValuesTest.java random -->
```java
@Test
void total() {
    int quantity = Shop.randomQuantity();
    assertEquals(quantity * 10, Shop.total(quantity));
}
```

After:

<!-- snippet: examples/junit5/fixed/src/test/java/shop/ValuesTest.java random -->
```java
@ParameterizedTest
@CsvSource({"1, 10", "5, 50", "6, 54", "10, 90"})
void total(int quantity, int expected) {
    assertEquals(expected, Shop.total(quantity));
}
```

## Order of a set

`Set.of` and `Map.of` change their order with every start of the JVM on
purpose. `HashSet` looks stable until somebody adds an element.

Before:

<!-- snippet: examples/junit5/flaky/src/test/java/shop/ValuesTest.java unordered -->
```java
@Test
void labels() {
    assertEquals("new, sale", String.join(", ", Shop.labels()));
}
```

After:

<!-- snippet: examples/junit5/fixed/src/test/java/shop/ValuesTest.java unordered -->
```java
@Test
void labels() {
    assertEquals(Set.of("new", "sale"), Shop.labels());
}
```

With AssertJ use `containsExactlyInAnyOrder`.

## Time zone

The test was right, the code was wrong. Before:

<!-- snippet: examples/junit5/flaky/src/main/java/shop/Shop.java timezone -->
```java
static LocalDate receiptDate(Instant time) {
    return LocalDate.ofInstant(time, ZoneId.systemDefault());
}
```

After:

<!-- snippet: examples/junit5/fixed/src/main/java/shop/Shop.java timezone -->
```java
static LocalDate receiptDate(Instant time) {
    return LocalDate.ofInstant(time, ZoneOffset.UTC);
}
```

For dates give the code a `java.time.Clock` and use `Clock.fixed(...)` in the
test. `LocalDate.now()` without an argument reads the zone and the date of the
machine.

## Timing

Before:

<!-- snippet: examples/junit5/flaky/src/test/java/shop/SharedTest.java timing -->
```java
@Test
void thumbnailIsReady() throws Exception {
    var thumbnail = Shop.makeThumbnail();
    Thread.sleep(400);
    assertTrue(thumbnail.isDone());
}
```

After:

<!-- snippet: examples/junit5/fixed/src/test/java/shop/SharedTest.java timing -->
```java
@Test
void thumbnailIsReady() throws Exception {
    var thumbnail = Shop.makeThumbnail();
    assertEquals("ready", thumbnail.get(60, TimeUnit.SECONDS)); // returns as soon as it is done
}
```

Without a future to wait for, use a `CountDownLatch`, or Awaitility:
`await().atMost(30, SECONDS).until(repository::count, equalTo(3L))`. On a busy
CI machine 5 seconds can be too short, so give real limits.

## Fixed port and shared file

Before:

<!-- snippet: examples/junit5/flaky/src/test/java/shop/SharedTest.java port -->
```java
@Test
void serverStarts() throws Exception {
    try (var server = Shop.serve(18768)) {
        Thread.sleep(2500); // stands for a few real requests
        assertEquals(18768, server.getLocalPort());
    }
}
```

<!-- snippet: examples/junit5/flaky/src/test/java/shop/SharedTest.java file -->
```java
@Test
void export() throws Exception {
    Path path = Path.of(System.getProperty("java.io.tmpdir"), "orders-export-java.csv");
    Shop.exportOrders(path, 100);
    assertEquals(100, Files.readAllLines(path).size());
    Files.delete(path);
}
```

After:

<!-- snippet: examples/junit5/fixed/src/test/java/shop/SharedTest.java port -->
```java
@Test
void serverStarts() throws Exception {
    try (var server = Shop.serve(0)) { // the system picks a free port
        Thread.sleep(1200);
        assertTrue(server.getLocalPort() > 0);
    }
}
```

<!-- snippet: examples/junit5/fixed/src/test/java/shop/SharedTest.java file -->
```java
@Test
void export(@TempDir Path folder) throws Exception { // a new folder for every test
    Path path = folder.resolve("orders-export.csv");
    Shop.exportOrders(path, 100);
    assertEquals(100, Files.readAllLines(path).size());
}
```

Spring Boot: `@SpringBootTest(webEnvironment = RANDOM_PORT)`.

If tests run in parallel inside one JVM and must touch something global, say so:
`@ResourceLock(Resources.SYSTEM_PROPERTIES)` lets only one of them run at a
time, `@Isolated` keeps a whole class alone. That is a correct use of a lock,
because system properties really exist only once.

## Network

Before:

<!-- snippet: examples/junit5/flaky/src/test/java/shop/SharedTest.java network -->
```java
@Test
void exchangeRateServiceAnswers() throws Exception {
    var connection = (HttpURLConnection) URI.create("http://example.com").toURL().openConnection();
    connection.setConnectTimeout(10_000);
    assertEquals(200, connection.getResponseCode());
}
```

After. The JDK has a small HTTP server:

<!-- snippet: examples/junit5/fixed/src/test/java/shop/SharedTest.java network -->
```java
@Test
void exchangeRateServiceAnswers() throws Exception {
    var service = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
    service.createContext("/", exchange -> {
        exchange.sendResponseHeaders(200, -1);
        exchange.close();
    });
    service.start();
    try {
        var uri = URI.create("http://127.0.0.1:" + service.getAddress().getPort());
        var connection = (HttpURLConnection) uri.toURL().openConnection();
        assertEquals(200, connection.getResponseCode());
    } finally {
        service.stop(0);
    }
}
```

WireMock and MockWebServer offer more. Testcontainers gives each run its own
database on a free port.
