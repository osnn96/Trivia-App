import itertools
import math
import re

EARTH_RADIUS_KM = 6371.0
MAX_EXACT_PERMUTATIONS = 5040

_TIME_RE = re.compile(r"(\d{1,2})[:.](\d{2})")
_FOOD_CATEGORIES = {"yemek", "food", "essen", "cibo"}
_NIGHTLIFE_CATEGORIES = {"gece hayatı", "nightlife", "nachtleben", "vita notturna"}
_LUNCH_HINTS = ("öğle", "ogle", "lunch", "mittag", "pranzo")
_DINNER_HINTS = ("akşam", "aksam", "dinner", "abend", "cena", "aperitif", "aperitivo")


def parse_lat_lon_text(text):
    """Parse a 'lat, lon' coordinate string if present, returning (lat, lon) or None."""
    if not isinstance(text, str):
        return None
    cleaned = text.strip()
    match = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*[,;\s]\s*(-?\d+(?:\.\d+)?)", cleaned)
    if not match:
        return None
    lat = float(match.group(1))
    lon = float(match.group(2))
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return None
    return lat, lon


def haversine_km(lat1, lon1, lat2, lon2):
    """Compute great-circle distance in kilometers between two WGS84 points."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _parse_start_minutes(time_text):
    if not isinstance(time_text, str):
        return None
    match = _TIME_RE.search(time_text)
    if not match:
        return None
    hours, minutes = int(match.group(1)), int(match.group(2))
    if 0 <= hours <= 23 and 0 <= minutes <= 59:
        return hours * 60 + minutes
    return None


def _classify_activity_role(activity):
    start_min = _parse_start_minutes(activity.get("zaman", ""))
    category = str(activity.get("kategori", "")).strip().lower()
    summary = f"{activity.get('yer', '')} {activity.get('aciklama', '')}".lower()

    if category in _NIGHTLIFE_CATEGORIES:
        return "evening"
    if start_min is not None and start_min >= 18 * 60 + 30:
        return "evening"
    if any(hint in summary for hint in _DINNER_HINTS) and (
        start_min is None or start_min >= 17 * 60
    ):
        return "evening"

    if start_min is not None and 11 * 60 + 30 <= start_min <= 14 * 60 + 30:
        if category in _FOOD_CATEGORIES or any(hint in summary for hint in _LUNCH_HINTS):
            return "lunch"

    return "daytime"


def route_distance_km(depot, coords_list, round_trip=True):
    """Compute total route distance starting from depot through ordered stops."""
    if not coords_list:
        return 0.0
    total = haversine_km(depot[0], depot[1], coords_list[0][0], coords_list[0][1])
    for idx in range(len(coords_list) - 1):
        p1, p2 = coords_list[idx], coords_list[idx + 1]
        total += haversine_km(p1[0], p1[1], p2[0], p2[1])
    if round_trip:
        last = coords_list[-1]
        total += haversine_km(last[0], last[1], depot[0], depot[1])
    return total


def _nearest_neighbor_order(depot, items, coord_fn, round_trip):
    """Greedy nearest-neighbor fallback when exact permutation count is too high."""
    if len(items) <= 1:
        return list(items)

    role_slots = [_classify_activity_role(item) for item in items]
    pools = {}
    for item, role in zip(items, role_slots):
        pools.setdefault(role, []).append(item)

    ordered = []
    cur_lat, cur_lon = depot
    for slot_role in role_slots:
        candidates = pools[slot_role]
        best_idx = min(
            range(len(candidates)),
            key=lambda i: haversine_km(cur_lat, cur_lon, *coord_fn(candidates[i])),
        )
        chosen = candidates.pop(best_idx)
        ordered.append(chosen)
        cur_lat, cur_lon = coord_fn(chosen)

    # 2-opt refinement within identical-role positions
    improved = True
    best_dist = route_distance_km(depot, [coord_fn(x) for x in ordered], round_trip)
    while improved:
        improved = False
        for i in range(len(ordered)):
            for j in range(i + 1, len(ordered)):
                if role_slots[i] != role_slots[j]:
                    continue
                candidate = list(ordered)
                candidate[i], candidate[j] = candidate[j], candidate[i]
                cand_dist = route_distance_km(
                    depot, [coord_fn(x) for x in candidate], round_trip
                )
                if cand_dist + 1e-6 < best_dist:
                    ordered = candidate
                    best_dist = cand_dist
                    improved = True
    return ordered


def _optimize_day_items(depot, items, coord_fn, round_trip=True):
    """Find the lowest-distance ordering respecting each slot's time-of-day role."""
    if len(items) <= 1:
        coords = [coord_fn(x) for x in items]
        dist = route_distance_km(depot, coords, round_trip)
        return list(items), dist, dist

    original_dist = route_distance_km(depot, [coord_fn(x) for x in items], round_trip)
    role_slots = [_classify_activity_role(item) for item in items]
    grouped = {}
    for item, role in zip(items, role_slots):
        grouped.setdefault(role, []).append(item)

    perm_count = 1
    for group in grouped.values():
        perm_count *= math.factorial(len(group))
        if perm_count > MAX_EXACT_PERMUTATIONS:
            break

    if perm_count > MAX_EXACT_PERMUTATIONS:
        ordered = _nearest_neighbor_order(depot, items, coord_fn, round_trip)
        best_dist = route_distance_km(depot, [coord_fn(x) for x in ordered], round_trip)
        if best_dist + 1e-6 < original_dist:
            return ordered, original_dist, best_dist
        return list(items), original_dist, original_dist

    role_order = list(grouped.keys())
    role_perms = [list(itertools.permutations(grouped[r])) for r in role_order]

    best_order = list(items)
    best_dist = original_dist
    for combo in itertools.product(*role_perms):
        role_iters = {r: iter(seq) for r, seq in zip(role_order, combo)}
        candidate = [next(role_iters[slot_role]) for slot_role in role_slots]
        cand_dist = route_distance_km(depot, [coord_fn(x) for x in candidate], round_trip)
        if cand_dist + 1e-6 < best_dist:
            best_dist = cand_dist
            best_order = candidate

    return best_order, original_dist, best_dist


def _extract_valid_coords(activity):
    try:
        lat = float(activity.get("lat"))
        lon = float(activity.get("lon"))
    except (TypeError, ValueError):
        return None
    if math.isnan(lat) or math.isnan(lon):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return None
    return lat, lon


def optimize_plan_routes(plan_data, accommodation, round_trip=True):
    """Reorder each day's selected activities with coordinates around the accommodation.

    Preserves unselected and coordinate-less activities and keeps chronological
    time slots matched to compatible time-of-day roles (daytime, lunch, evening).
    """
    acc_coords = _extract_valid_coords(accommodation or {})
    if acc_coords is None:
        return {"status": "invalid_accommodation", "before_km": 0.0, "after_km": 0.0, "routed_places": 0}

    total_before = 0.0
    total_after = 0.0
    routed_places = 0

    for day in plan_data.get("plan", []):
        activities = day.get("aktiviteler", [])
        indexed_valid = []
        for idx, activity in enumerate(activities):
            if not activity.get("secili", True):
                continue
            coords = _extract_valid_coords(activity)
            if coords is not None:
                indexed_valid.append((idx, activity, coords))

        if not indexed_valid:
            continue

        routed_places += len(indexed_valid)
        valid_activities = [item[1] for item in indexed_valid]
        coord_map = {id(item[1]): item[2] for item in indexed_valid}

        reordered, before_km, after_km = _optimize_day_items(
            acc_coords,
            valid_activities,
            lambda act: coord_map[id(act)],
            round_trip=round_trip,
        )
        total_before += before_km
        total_after += after_km

        if [id(a) for a in reordered] != [id(a) for a in valid_activities]:
            # Keep original chronological time labels aligned to the reordered slots
            slot_times = [a.get("zaman", "") for a in valid_activities]
            has_all_times = all(isinstance(t, str) and t.strip() for t in slot_times)
            updated_activities = list(activities)
            for (orig_idx, _, _), new_act, slot_time in zip(
                indexed_valid, reordered, slot_times
            ):
                if has_all_times:
                    new_act["zaman"] = slot_time
                updated_activities[orig_idx] = new_act
            day["aktiviteler"] = updated_activities

    if routed_places == 0:
        return {"status": "no_valid_places", "before_km": 0.0, "after_km": 0.0, "routed_places": 0}

    saved_km = max(0.0, total_before - total_after)
    return {
        "status": "improved" if saved_km > 1e-4 else "optimal",
        "before_km": total_before,
        "after_km": total_after,
        "saved_km": saved_km,
        "routed_places": routed_places,
    }
