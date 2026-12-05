package org.graphmine;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.util.HashMap;
import java.util.Map;

/** Only reviewed upstream adapters may be registered here. */
public final class Registry {
    public record Key(String problem, String backend) {}
    @FunctionalInterface public interface Adapter { JsonNode run(JsonNode request) throws Exception; }
    private final Map<Key, Adapter> adapters = new HashMap<>();

    public void register(String problem, String backend, Adapter adapter) {
        if (adapters.putIfAbsent(new Key(problem, backend), adapter) != null)
            throw new IllegalArgumentException("Duplicate problem/backend: " + problem + "/" + backend);
    }
    public JsonNode catalog(ObjectMapper json) throws IOException {
        try (var resource = Registry.class.getResourceAsStream("/catalog.json")) {
            if (resource == null) throw new IOException("Missing packaged catalog");
            return json.readTree(resource);
        }
    }
    public JsonNode run(JsonNode request) throws Exception {
        var key = new Key(request.path("problem").asText(), request.path("backend").asText());
        var adapter = adapters.get(key);
        if (adapter == null) throw new UnsupportedOperationException("No approved Java backend: " + key);
        return adapter.run(request);
    }
}
