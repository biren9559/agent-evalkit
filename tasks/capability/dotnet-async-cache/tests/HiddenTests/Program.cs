// Hidden tests for dotnet-async-cache. Copied to /tests at verification time.
// Loads are held open with TaskCompletionSource, so ordering doesn't depend on sleeps.

using Caching;

return await Runner.Run([
    ("cached_value_is_reused", CachedValueIsReused),
    ("overlapping_callers_share_one_load", OverlappingCallersShareOneLoad),
    ("racing_threads_share_one_load", RacingThreadsShareOneLoad),
    ("different_keys_do_not_wait_for_each_other", DifferentKeysDoNotWait),
    ("slow_synchronous_factory_does_not_block_other_keys", SlowSynchronousFactoryDoesNotBlockOtherKeys),
    ("failure_reaches_all_waiters_and_is_not_cached", FailureReachesAllWaitersAndIsNotCached),
    ("synchronous_throw_is_not_cached", SynchronousThrowIsNotCached),
    ("cancelling_the_first_caller_keeps_the_load", CancellingTheFirstCallerKeepsTheLoad),
    ("value_expires_after_ttl", ValueExpiresAfterTtl),
    ("ttl_starts_when_the_load_finishes", TtlStartsWhenTheLoadFinishes),
    ("invalidate_forces_reload", InvalidateForcesReload),
    ("invalidate_during_load_discards_the_result", InvalidateDuringLoadDiscardsTheResult),
    ("old_load_does_not_overwrite_a_newer_one", OldLoadDoesNotOverwriteANewerOne),
    ("old_failure_does_not_evict_a_newer_value", OldFailureDoesNotEvictANewerValue),
]);

static AsyncCache<string, string> NewCache(FakeClock? clock = null) =>
    new(TimeSpan.FromMinutes(5), clock ?? new FakeClock());

static TaskCompletionSource<string> NewLoad() => new(TaskCreationOptions.RunContinuationsAsynchronously);

// Reads the key with a factory that returns `fallback`, so the result shows whether a cached value was used.
static Task<string> Read(AsyncCache<string, string> cache, string key, string fallback = "reloaded") =>
    cache.GetOrAddAsync(key, _ => Task.FromResult(fallback));

static async Task CachedValueIsReused()
{
    var cache = NewCache();
    Check.Equal("a", await cache.GetOrAddAsync("k", _ => Task.FromResult("a")), "first read");
    Check.Equal("a", await Read(cache, "k"), "second read");
}

static async Task OverlappingCallersShareOneLoad()
{
    var cache = NewCache();
    var load = NewLoad();
    var calls = 0;
    var readers = Enumerable.Range(0, 50)
        .Select(_ => cache.GetOrAddAsync("k", _ => { Interlocked.Increment(ref calls); return load.Task; }))
        .ToArray();
    load.SetResult("v");
    foreach (var value in await Task.WhenAll(readers))
        Check.Equal("v", value, "shared value");
    Check.Equal(1, calls, "factory calls");
}

static async Task RacingThreadsShareOneLoad()
{
    const int threads = 8;
    for (var round = 0; round < 300; round++)
    {
        var cache = NewCache();
        var calls = 0;
        using var start = new Barrier(threads);
        var readers = Enumerable.Range(0, threads).Select(_ => Task.Factory.StartNew(() =>
        {
            start.SignalAndWait();
            return cache.GetOrAddAsync("k", async _ =>
            {
                Interlocked.Increment(ref calls);
                await Task.Yield();
                return "v";
            });
        }, CancellationToken.None, TaskCreationOptions.LongRunning, TaskScheduler.Default).Unwrap());
        await Task.WhenAll(readers);
        Check.Equal(1, calls, $"factory calls in round {round}");
    }
}

static async Task DifferentKeysDoNotWait()
{
    var cache = NewCache();
    var slow = NewLoad();
    var slowRead = cache.GetOrAddAsync("slow", _ => slow.Task);
    Check.Equal("fast", await Read(cache, "other", "fast"), "other key while the first is loading");
    slow.SetResult("slow");
    Check.Equal("slow", await slowRead, "slow key");
}

static async Task SlowSynchronousFactoryDoesNotBlockOtherKeys()
{
    var cache = NewCache();
    using var entered = new ManualResetEventSlim();
    using var release = new ManualResetEventSlim();
    var slowRead = Task.Run(() => cache.GetOrAddAsync("slow", _ =>
    {
        entered.Set();
        release.Wait();
        return Task.FromResult("slow");
    }));
    entered.Wait();
    try
    {
        var other = Task.Run(() => Read(cache, "other", "fast"));
        Check.Equal("fast", await other.WaitAsync(TimeSpan.FromSeconds(5)), "other key while a factory is blocking");
    }
    finally
    {
        release.Set();
    }
    await slowRead;
}

static async Task FailureReachesAllWaitersAndIsNotCached()
{
    var cache = NewCache();
    var load = NewLoad();
    var first = cache.GetOrAddAsync("k", _ => load.Task);
    var second = cache.GetOrAddAsync("k", _ => load.Task);
    load.SetException(new InvalidOperationException("db down"));
    await Check.Throws<InvalidOperationException>(() => first, "first waiter");
    await Check.Throws<InvalidOperationException>(() => second, "second waiter");
    Check.Equal("reloaded", await Read(cache, "k"), "read after a failure");
}

static async Task SynchronousThrowIsNotCached()
{
    var cache = NewCache();
    await Check.Throws<InvalidOperationException>(
        () => cache.GetOrAddAsync("k", _ => throw new InvalidOperationException("db down")), "failing read");
    Check.Equal("reloaded", await Read(cache, "k"), "read after a failure");
}

static async Task CancellingTheFirstCallerKeepsTheLoad()
{
    var cache = NewCache();
    var load = NewLoad();
    using var cts = new CancellationTokenSource();
    var first = cache.GetOrAddAsync("k", _ => load.Task, cts.Token);
    var second = cache.GetOrAddAsync("k", _ => Task.FromResult("duplicate load"));
    cts.Cancel();
    await Check.Throws<OperationCanceledException>(() => first, "cancelled caller");
    load.SetResult("v");
    Check.Equal("v", await second, "other caller");
    Check.Equal("v", await Read(cache, "k"), "read after the load");
}

static async Task ValueExpiresAfterTtl()
{
    var clock = new FakeClock();
    var cache = NewCache(clock);
    await Read(cache, "k", "old");
    clock.Advance(TimeSpan.FromMinutes(4));
    Check.Equal("old", await Read(cache, "k"), "read before the time to live");
    clock.Advance(TimeSpan.FromMinutes(2));
    Check.Equal("reloaded", await Read(cache, "k"), "read after the time to live");
}

static async Task TtlStartsWhenTheLoadFinishes()
{
    var clock = new FakeClock();
    var cache = NewCache(clock);
    var load = NewLoad();
    var first = cache.GetOrAddAsync("k", _ => load.Task);
    clock.Advance(TimeSpan.FromMinutes(10));   // the load takes longer than the time to live
    var second = cache.GetOrAddAsync("k", _ => Task.FromResult("duplicate load"));
    load.SetResult("v");
    Check.Equal("v", await first, "first caller");
    Check.Equal("v", await second, "caller that joined late");
    clock.Advance(TimeSpan.FromMinutes(4));
    Check.Equal("v", await Read(cache, "k"), "read 4 minutes after the load finished");
}

static async Task InvalidateForcesReload()
{
    var cache = NewCache();
    await Read(cache, "k", "old");
    cache.Invalidate("k");
    Check.Equal("reloaded", await Read(cache, "k"), "read after Invalidate");
}

static async Task InvalidateDuringLoadDiscardsTheResult()
{
    var cache = NewCache();
    var load = NewLoad();
    var waiting = cache.GetOrAddAsync("k", _ => load.Task);
    cache.Invalidate("k");
    load.SetResult("old");
    Check.Equal("old", await waiting, "caller that was already waiting");
    Check.Equal("reloaded", await Read(cache, "k"), "read after Invalidate");
}

static async Task OldLoadDoesNotOverwriteANewerOne()
{
    var cache = NewCache();
    var oldLoad = NewLoad();
    var newLoad = NewLoad();
    var oldRead = cache.GetOrAddAsync("k", _ => oldLoad.Task);
    cache.Invalidate("k");
    var newRead = cache.GetOrAddAsync("k", _ => newLoad.Task);
    newLoad.SetResult("new");
    Check.Equal("new", await newRead, "caller after Invalidate");
    oldLoad.SetResult("old");
    Check.Equal("old", await oldRead, "caller before Invalidate");
    Check.Equal("new", await Read(cache, "k"), "read after both loads");
}

static async Task OldFailureDoesNotEvictANewerValue()
{
    var cache = NewCache();
    var oldLoad = NewLoad();
    var oldRead = cache.GetOrAddAsync("k", _ => oldLoad.Task);
    cache.Invalidate("k");
    Check.Equal("new", await Read(cache, "k", "new"), "caller after Invalidate");
    oldLoad.SetException(new InvalidOperationException("db down"));
    await Check.Throws<InvalidOperationException>(() => oldRead, "caller before Invalidate");
    Check.Equal("new", await Read(cache, "k"), "read after the old load failed");
}

sealed class FakeClock : TimeProvider
{
    private long _ticks = new DateTimeOffset(2026, 1, 1, 0, 0, 0, TimeSpan.Zero).Ticks;

    public void Advance(TimeSpan by) => Interlocked.Add(ref _ticks, by.Ticks);
    public override DateTimeOffset GetUtcNow() => new(Interlocked.Read(ref _ticks), TimeSpan.Zero);
    public override long TimestampFrequency => TimeSpan.TicksPerSecond;
    public override long GetTimestamp() => Interlocked.Read(ref _ticks);
}
