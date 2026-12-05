function graphmine_worker()
%GRAPHMINE_WORKER One JSON request on standard input, one response on stdout.
    try
        raw = fread(0, Inf, '*uint8')';
        request = jsondecode(native2unicode(raw, 'UTF-8'));
        result = graphmine_registry(request);
    catch failure
        code = 'invalid_input';
        if strcmp(failure.identifier, 'graphmine:backend_unavailable')
            code = 'backend_unavailable';
        end
        result = struct('error', struct('code', code, 'message', failure.message));
    end
    fprintf(1, '%s\n', jsonencode(result));
end
