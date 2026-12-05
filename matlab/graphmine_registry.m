function result = graphmine_registry(request)
%GRAPHMINE_REGISTRY Metadata and approved MATLAB adapters.
% Algorithms remain empty until the separate license gate is approved.
    if ~isstruct(request) || ~isscalar(request) || ~isfield(request, 'command')
        error('graphmine:invalid_input', 'Expected a command object');
    end
    switch request.command
        case 'catalog'
            result = jsondecode(fileread(fullfile(fileparts(mfilename('fullpath')), 'catalog.json')));
        case 'run'
            error('graphmine:backend_unavailable', 'No approved MATLAB backend is registered');
        otherwise
            error('graphmine:invalid_input', 'Unknown command');
    end
end
