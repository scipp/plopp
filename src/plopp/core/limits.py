# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2023 Scipp contributors (https://github.com/scipp)

from typing import Literal

import numpy as np
import scipp as sc

from .utils import merge_masks


def is_datetime(x: sc.Variable | sc.DataArray) -> bool:
    """
    Check if the variable or data array is of datetime type.

    Parameters
    ----------
    x:
        The variable or data array to check.
    """
    return x.dtype == sc.DType.datetime64


def find_limits(
    x: sc.Variable | sc.DataArray,
    scale: Literal['linear', 'log'] = 'linear',
    pad: bool = False,
) -> tuple[sc.Variable, sc.Variable]:
    """
    Find sensible limits, depending on linear or log scale.
    If there are no finite values in the array, raise an error.
    If there are no positive values in the array, and the scale is log, fall back to
    some sensible default values.

    Parameters
    ----------
    x:
        The data for which to find the limits.
    scale:
        The scale to use for the limits.
    pad:
        Whether to pad the limits.
    """
    is_dt = is_datetime(x)
    # Computing limits for string arrays is not supported, so we convert them to
    # dummy numerical arrays.
    if x.dtype == sc.DType.string:
        x = sc.arange(x.dim, float(len(x)), unit=x.unit)
    if getattr(x, 'masks', None):
        one_mask = merge_masks(x.masks)
        # If all values are masked, we will not be able to compute limits, so we do not
        # replace with NaN in that case.
        if int(one_mask.broadcast(sizes=x.sizes).sum()) < x.size:
            x = sc.where(
                one_mask,
                sc.scalar(np.nan, unit=x.unit),
                x.data.to(dtype='float64'),
            )
    v = x.values
    finite_inds = np.isfinite(v)
    if np.sum(finite_inds) == 0:
        return (sc.scalar(np.nan, unit=x.unit), sc.scalar(np.nan, unit=x.unit))
    finite_vals = v[finite_inds]
    finite_max = None
    if scale == "log":
        if is_dt:
            finite_min = np.amin(finite_vals)
        else:
            positives = finite_vals > 0
            if np.sum(positives) == 0:
                finite_min = 0.1
                finite_max = 1.0
            else:
                initial = (np.finfo if v.dtype.kind == 'f' else np.iinfo)(v.dtype).max
                finite_min = np.amin(
                    finite_vals, initial=initial, where=finite_vals > 0
                )
    else:
        finite_min = np.amin(finite_vals)
    if finite_max is None:
        finite_max = np.amax(finite_vals)
    if pad:
        delta = 0.05
        if (scale == 'log') and (not is_dt):
            p = (finite_max / finite_min) ** delta
            finite_min /= p
            finite_max *= p
        if scale == 'linear':
            p = (finite_max - finite_min) * delta
            finite_min -= p
            finite_max += p
    return (sc.scalar(finite_min, unit=x.unit), sc.scalar(finite_max, unit=x.unit))


def fix_empty_range(
    lims: tuple[sc.Variable, sc.Variable], scale: Literal['linear', 'log']
) -> tuple[sc.Variable, sc.Variable]:
    """
    Range correction in case xmin == xmax
    """
    if scale not in ('linear', 'log'):
        raise ValueError(f"fix_empty_range: Unsupported scale: {scale}")
    is_linear = scale == 'linear'
    lower, upper = lims
    if lower.unit != upper.unit:
        raise ValueError("fix_empty_range: Lower and upper have different units")
    # We decompose value and unit to avoid operation exceptions when unit=None.
    unit = lower.unit
    if np.isnan(lower.value) or np.isnan(upper.value):
        lower, upper = (sc.scalar(0.0, unit=unit), sc.scalar(0.0, unit=unit))
    if lower.value != upper.value:
        return (lower, upper)
    if lower.value == 0.0:
        if is_linear:
            return (sc.scalar(-0.5, unit=unit), sc.scalar(0.5, unit=unit))
        else:
            return (sc.scalar(0.1, unit=unit), sc.scalar(10.0, unit=unit))
    else:
        if is_datetime(lower):
            dx = sc.scalar(1, unit=unit, dtype=int)
            return (lower - dx, upper + dx)
        else:
            if is_linear:
                dx = sc.scalar(0.5 * abs(lower.value), unit=unit)
                return (lower - dx, upper + dx)
            else:
                dx = 10.0
                return (
                    sc.scalar(lower.value / dx, unit=unit),
                    sc.scalar(upper.value * dx, unit=unit),
                )
