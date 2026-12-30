"""Tests for PriceCache."""

from app.market.cache import PriceCache


class TestPriceCache:
    """Unit tests for the PriceCache."""

    def test_update_and_get(self):
        """Test updating and getting a price."""
        cache = PriceCache()
        update = cache.update("AAPL", 190.50)
        assert update.ticker == "AAPL"
        assert update.price == 190.50
        assert cache.get("AAPL") == update

    def test_first_update_is_flat(self):
        """Test that the first update has flat direction."""
        cache = PriceCache()
        update = cache.update("AAPL", 190.50)
        assert update.direction == "flat"
        assert update.previous_price == 190.50

    def test_direction_up(self):
        """Test price update with upward direction."""
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        update = cache.update("AAPL", 191.00)
        assert update.direction == "up"
        assert update.change == 1.00

    def test_direction_down(self):
        """Test price update with downward direction."""
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        update = cache.update("AAPL", 189.00)
        assert update.direction == "down"
        assert update.change == -1.00

    def test_remove(self):
        """Test removing a ticker from cache."""
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        cache.remove("AAPL")
        assert cache.get("AAPL") is None

    def test_remove_nonexistent(self):
        """Test removing a ticker that doesn't exist."""
        cache = PriceCache()
        cache.remove("AAPL")  # Should not raise

    def test_get_all(self):
        """Test getting all prices."""
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        cache.update("GOOGL", 175.00)
        all_prices = cache.get_all()
        assert set(all_prices.keys()) == {"AAPL", "GOOGL"}

    def test_version_increments(self):
        """Test that version counter increments."""
        cache = PriceCache()
        v0 = cache.version
        cache.update("AAPL", 190.00)
        assert cache.version == v0 + 1
        cache.update("AAPL", 191.00)
        assert cache.version == v0 + 2

    def test_get_price_convenience(self):
        """Test the convenience get_price method."""
        cache = PriceCache()
        cache.update("AAPL", 190.50)
        assert cache.get_price("AAPL") == 190.50
        assert cache.get_price("NOPE") is None

    def test_len(self):
        """Test __len__ method."""
        cache = PriceCache()
        assert len(cache) == 0
        cache.update("AAPL", 190.00)
        assert len(cache) == 1
        cache.update("GOOGL", 175.00)
        assert len(cache) == 2

    def test_contains(self):
        """Test __contains__ method."""
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        assert "AAPL" in cache
        assert "GOOGL" not in cache

    def test_custom_timestamp(self):
        """Test updating with a custom timestamp."""
        cache = PriceCache()
        custom_ts = 1234567890.0
        update = cache.update("AAPL", 190.50, timestamp=custom_ts)
        assert update.timestamp == custom_ts

    def test_price_rounding(self):
        """Test that prices are rounded to 2 decimal places."""
        cache = PriceCache()
        update = cache.update("AAPL", 190.12345)
        assert update.price == 190.12

    def test_reference_price_defaults_to_first_price(self):
        """Test that the first price is the reference until the ticker is removed."""
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        assert cache.update("AAPL", 195.00).reference_price == 190.00
        cache.remove("AAPL")
        assert cache.update("AAPL", 195.00).reference_price == 195.00

    def test_reference_price_can_be_set_and_is_kept(self):
        """Test that an explicit reference price is kept when later updates omit it."""
        cache = PriceCache()
        cache.update("AAPL", 190.00, reference_price=188.00)
        assert cache.update("AAPL", 191.00).reference_price == 188.00
        assert cache.update("AAPL", 191.00, reference_price=189.00).reference_price == 189.00

    def test_remove_bumps_version_only_if_present(self):
        """Test that removing a priced ticker is visible to SSE clients."""
        cache = PriceCache()
        cache.update("AAPL", 190.00)
        version = cache.version
        cache.remove("AAPL")
        assert cache.version == version + 1
        cache.remove("AAPL")
        assert cache.version == version + 1

    def test_feed_freshness(self, monkeypatch):
        """Test that the feed is fresh for 60 seconds after a success."""
        now = 1_000_000.0
        monkeypatch.setattr("app.market.cache.time.time", lambda: now)
        cache = PriceCache()
        assert not cache.is_feed_fresh()  # Never succeeded

        cache.mark_feed_success()
        now += 60
        assert cache.is_feed_fresh()
        now += 1
        assert not cache.is_feed_fresh()

    def test_price_age_does_not_affect_feed_freshness(self):
        """Test that delayed data from a healthy feed is fresh."""
        cache = PriceCache()
        cache.update("AAPL", 190.00, timestamp=1.0)
        cache.mark_feed_success()
        assert cache.is_feed_fresh()
