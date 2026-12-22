"""Reversible filters for corrupted single-session price bars."""

from collections import defaultdict
import math

DEFAULT_SPIKE_THRESHOLD = 0.30
DEFAULT_SNAPBACK_TOLERANCE = 0.10


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _validate_thresholds(spike_threshold, snapback_tolerance):
    if not math.isfinite(spike_threshold) or spike_threshold < 0:
        raise ValueError("spike_threshold must be a non-negative finite number")
    if not math.isfinite(snapback_tolerance) or snapback_tolerance < 0:
        raise ValueError("snapback_tolerance must be a non-negative finite number")


def _spike_snapbacks(bars, final_date, spike_threshold, snapback_tolerance):
    for index in range(1, len(bars) - 1):
        previous, current, following = bars[index - 1:index + 2]
        if not all(isinstance(row, (list, tuple)) and len(row) > 4 for row in (previous, current, following)):
            continue
        current_date = current[0]
        if not isinstance(current_date, str) or current_date == final_date:
            continue

        previous_close = _number(previous[4])
        current_close = _number(current[4])
        following_close = _number(following[4])
        if not all(
            close is not None and close > 0
            for close in (previous_close, current_close, following_close)
        ):
            continue

        spike = abs(current_close / previous_close - 1)
        snapback = abs(following_close / previous_close - 1)
        if spike >= spike_threshold and snapback <= snapback_tolerance:
            yield index, current_date


def find_phantom_bar_dates(
    bars,
    final_date=None,
    spike_threshold=DEFAULT_SPIKE_THRESHOLD,
    snapback_tolerance=DEFAULT_SNAPBACK_TOLERANCE,
    cross_market_dates=None,
):
    """Return dates of reversible spike bars with a corruption signal."""
    _validate_thresholds(spike_threshold, snapback_tolerance)
    cross_market_dates = set(cross_market_dates or ())
    phantom_dates = set()
    for index, current_date in _spike_snapbacks(
        bars, final_date, spike_threshold, snapback_tolerance,
    ):
        current = bars[index]
        volume = _number(current[5]) if len(current) > 5 else None
        ohlc = [_number(current[position]) for position in range(1, 5)] if len(current) > 4 else []
        is_flat = bool(ohlc) and all(value is not None for value in ohlc) and len(set(ohlc)) == 1
        if volume == 0 or is_flat or current_date in cross_market_dates:
            phantom_dates.add(current_date)
    return phantom_dates


def find_cross_market_phantom_dates(
    bars_by_symbol,
    final_date=None,
    spike_threshold=DEFAULT_SPIKE_THRESHOLD,
    snapback_tolerance=DEFAULT_SNAPBACK_TOLERANCE,
    min_symbols=2,
):
    """Find spike/snap-back dates shared by at least ``min_symbols`` symbols."""
    _validate_thresholds(spike_threshold, snapback_tolerance)
    if not isinstance(min_symbols, int) or min_symbols < 1:
        raise ValueError("min_symbols must be a positive integer")
    symbols_by_date = defaultdict(set)
    for symbol, bars in bars_by_symbol.items():
        for _, current_date in _spike_snapbacks(
            bars, final_date, spike_threshold, snapback_tolerance,
        ):
            symbols_by_date[current_date].add(symbol)
    return {
        current_date
        for current_date, symbols in symbols_by_date.items()
        if len(symbols) >= min_symbols
    }


def filter_phantom_bars(bars, phantom_dates):
    """Split bars by date without mutating the original sequence or rows."""
    phantom_dates = set(phantom_dates)
    cleaned_bars = []
    removed_bars = []
    for bar in bars:
        current_date = bar[0] if isinstance(bar, (list, tuple)) and bar else None
        (removed_bars if current_date in phantom_dates else cleaned_bars).append(bar)
    return cleaned_bars, removed_bars
