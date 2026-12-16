"""Prayer times for supported Egyptian cities, calculated on the device."""

from datetime import datetime, time, timedelta, timezone
from functools import lru_cache
from math import acos, asin, atan, atan2, cos, degrees, radians, sin, tan
from zoneinfo import ZoneInfo

CAIRO_ZONE = ZoneInfo("Africa/Cairo")
PRAYERS = ("Fajr", "Dhuhr", "Asr", "Maghrib", "Isha")
CITIES = {
    "Cairo": (30.0444, 31.2357),
    "Giza": (30.0131, 31.2089),
    "Alexandria": (31.2001, 29.9187),
    "Mansoura": (31.0409, 31.3785),
    "Aswan": (24.0889, 32.8998),
}


def sun_position(moment):
    # Days since J2000. The equation of time is expressed in hours.
    days = moment.timestamp() / 86400 - 10957.5
    anomaly = radians((357.529 + 0.98560028 * days) % 360)
    mean_longitude = (280.459 + 0.98564736 * days) % 360
    longitude = radians((mean_longitude + 1.915 * sin(anomaly) + 0.020 * sin(2 * anomaly)) % 360)
    tilt = radians(23.439 - 0.00000036 * days)
    right_ascension = degrees(atan2(cos(tilt) * sin(longitude), cos(longitude))) % 360
    return (mean_longitude - right_ascension + 180) % 360 / 15 - 12, asin(sin(tilt) * sin(longitude))


@lru_cache(maxsize=128)
def prayer_times(day, city):
    latitude, longitude = CITIES[city]
    latitude = radians(latitude)
    midnight = datetime.combine(day, time.min, timezone.utc)

    def at_altitude(altitude, guess, direction):
        equation, declination = sun_position(midnight + timedelta(hours=guess))
        noon = 12 - longitude / 15 - equation
        if altitude is None:
            # Standard Asr starts when the additional shadow is one object length.
            altitude = degrees(atan(1 / (1 + tan(abs(latitude - declination)))))
        ratio = (sin(radians(altitude)) - sin(latitude) * sin(declination)) / (cos(latitude) * cos(declination))
        return noon + direction * degrees(acos(max(-1, min(1, ratio)))) / 15

    equation, _ = sun_position(midnight + timedelta(hours=10))
    noon = 12 - longitude / 15 - equation
    # Egyptian General Authority of Survey uses 19.5° at Fajr and 17.5° at Isha.
    hours = (
        at_altitude(-19.5, 3, -1), noon, at_altitude(None, 13, 1),
        at_altitude(-0.833, 16, 1), at_altitude(-17.5, 18, 1),
    )
    return tuple((name, int((midnight + timedelta(minutes=round(hour * 60))).timestamp()))
                 for name, hour in zip(PRAYERS, hours))
