#include <gunrock/app/hits/hits_app.cu>
#include <cstdio>
#include <iostream>
#include <vector>

int main() {
    if (cudaSetDevice(0) != cudaSuccess) return 2;
    int n, m;
    while (std::cin >> n >> m) {
        if (n < 1 || n > 1000 || m < 1 || m > 100000) return 4;
        std::vector<int> offsets(n+1), indices(m);
        for (auto& value: offsets) std::cin >> value;
        for (auto& value: indices) std::cin >> value;
        if (!std::cin) return 5;
        std::vector<double> hubs(n), authorities(n);
        const double elapsed = hits<int, int, double>(n, m, offsets.data(), indices.data(),
            10000, 1e-12f, 1, hubs.data(), authorities.data(), gunrock::util::HOST);
        if (cudaDeviceSynchronize() != cudaSuccess) return 3;
        std::printf("{\"upstream_ms\":%.17g,\"hubs\":[", elapsed);
        for (int i=0; i<n; ++i) std::printf("%s%.17g", i ? "," : "", hubs[i]);
        std::printf("],\"authorities\":[");
        for (int i=0; i<n; ++i) std::printf("%s%.17g", i ? "," : "", authorities[i]);
        std::puts("]}");
        std::fflush(stdout);
    }
}
