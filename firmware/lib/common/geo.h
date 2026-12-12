#pragma once
// Positions as int32 degrees * 1e5 (about 1 m per unit of latitude) and short distances between them.
// Pure C++ (host test: tools/test_field.cpp).
#include <math.h>
#include <stdint.h>

namespace geo {

constexpr double M_PER_E5 = 1.11319;        // meters per 1e-5 degree of latitude

inline int32_t toE5(double deg) { return (int32_t)lround(deg * 1e5); }

// Flat-earth distance in meters: within 0.1 % of the great-circle distance for anything under ~50 km,
// which is all the firmware asks (site radius, tracker movement). Handles the 180 degree wrap.
inline float distM(int32_t lat1, int32_t lon1, int32_t lat2, int32_t lon2) {
  double dLat = (double)(lat2 - lat1);
  double dLon = (double)(lon2 - lon1);
  if (dLon > 18000000.0) dLon -= 36000000.0;
  if (dLon < -18000000.0) dLon += 36000000.0;
  double mid = ((double)lat1 + (double)lat2) / 2e5 * 0.017453292519943295;
  dLon *= cos(mid);
  return (float)(sqrt(dLat * dLat + dLon * dLon) * M_PER_E5);
}

}  // namespace geo
