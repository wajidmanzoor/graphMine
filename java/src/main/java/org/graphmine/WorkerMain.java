package org.graphmine;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.core.JsonParser;

/** One JSON request per process. Diagnostics never share protocol stdout. */
public final class WorkerMain {
    public static void main(String[] args) throws Exception {
        var protocol = System.out;
        System.setOut(System.err);
        var json = new ObjectMapper().enable(JsonParser.Feature.STRICT_DUPLICATE_DETECTION);
        var registry = new Registry();
        try {
            if (args.length == 1 && args[0].equals("catalog")) {
                protocol.println(json.writeValueAsString(registry.catalog(json)));
                return;
            }
            var request = json.readTree(System.in);
            if (request == null || !request.isObject()) throw new IllegalArgumentException("Expected a JSON object");
            var command = request.path("command").asText();
            var result = switch (command) {
                case "catalog" -> registry.catalog(json);
                case "run" -> registry.run(request);
                default -> throw new IllegalArgumentException("Unknown command");
            };
            protocol.println(json.writeValueAsString(result));
        } catch (Exception error) {
            var envelope = json.createObjectNode();
            var details = envelope.putObject("error");
            details.put("code", error instanceof UnsupportedOperationException ? "backend_unavailable" : "invalid_input");
            details.put("message", error.getMessage());
            protocol.println(json.writeValueAsString(envelope));
            System.exit(2);
        }
    }
}
