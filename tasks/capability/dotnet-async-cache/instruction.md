Our pricing service loads prices through the cache in `/app/src/AsyncCache/AsyncCache.cs`.
When traffic spikes, the database gets hit many times for the same product, and sometimes
we keep serving an old price after calling `Invalidate`.

Fix `AsyncCache` so that it does everything its documentation comment promises. Keep the
public API (type names, constructor, method signatures) the same, because other projects
compile against it. Don't add NuGet packages.
