// SPDX-License-Identifier: GPL-3.0
// Test-only adapter. No 1C session, input data store, network or host ABI.
#include "schema_enricher.h"

#include <iostream>
#include <nlohmann/json.hpp>
#include <stdexcept>
#include <string>

int main() {
    try {
        nlohmann::json input;
        std::cin >> input;
        const auto text = input.at("query").get<std::string>();
        const auto schema = input.at("schema").dump();
        if (text.empty() || text.size() > 64000 || schema.size() > 128000)
            throw std::invalid_argument("fixture bounds");
        std::cout << lineage::AnalyzeSourcesImpl(text, schema) << '\n';
        return 0;
    } catch (const std::exception&) {
        std::cerr << "Lineage fixture rejected\n";
        return 1;
    }
}
