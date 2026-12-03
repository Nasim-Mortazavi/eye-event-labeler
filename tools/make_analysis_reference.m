function make_analysis_reference(v12Folder)
% make_analysis_reference  What mainSequencePlot_v12 gives for made-up events.
%
% Writes tests/data/matlab_v12_main_sequence.mat. For a few sets of made-up
% events it holds what MATLAB V12 plots: amplitude, peak speed, which events
% are left out of the fit, and the fitted line. tests/test_analysis.py checks
% that the Python analysis gives the same.
%
%   make_analysis_reference('C:\path\to\V12')
%
% No recording is involved: the events are numbers typed in below.

addpath(v12Folder);
here    = fileparts(mfilename('fullpath'));
outFile = fullfile(here, '..', 'tests', 'data', 'matlab_v12_main_sequence.mat');

oldVisible = get(0, 'DefaultFigureVisible');
set(0, 'DefaultFigureVisible', 'off');          % no windows while this runs
restore = onCleanup(@() set(0, 'DefaultFigureVisible', oldVisible));
warning('off', 'eyeGUI:noEvents');

sets = {};

% 1. a line with small scatter and one wild point; two events of another
%    type and one event without amplitude are mixed in
k   = (1:12)';
amp = 2 + k;
vel = 30 * amp + 50 + 3 * sin(7 * k);
vel(6) = 900;
sets{end+1} = makeSet('one wild point', [amp; 5; 6; NaN], [vel; 40; 45; 300], ...
    [true(12, 1); false; false; true]);

% 2. scatter only
k   = (1:15)';
amp = 1 + 0.8 * k;
vel = 42 * amp + 20 + 12 * cos(3 * k);
sets{end+1} = makeSet('scatter only', amp, vel, true(15, 1));

% 3. two events: no line
sets{end+1} = makeSet('two events', [3; 8], [140; 300], true(2, 1));

% 4. five events of the same amplitude: no line
sets{end+1} = makeSet('same amplitude', 4 * ones(5, 1), [150; 160; 170; 180; 400], true(5, 1));

% 5. several wild points, above and below the line
k   = (1:25)';
amp = 0.5 + 0.6 * k;
vel = 35 * amp + 60 + 8 * sin(5 * k);
vel([4 13 21]) = [700; 20; 1200];
sets{end+1} = makeSet('several wild points', amp, vel, true(25, 1));

% 6. three events
sets{end+1} = makeSet('three events', [2; 5; 9], [120; 210; 500], true(3, 1));

% 7. no event of the type
sets{end+1} = makeSet('none of the type', [3; 4; 5], [100; 130; 160], false(3, 1));

% 8. events without a peak speed (labelled over invalid data)
k   = (1:10)';
amp = 3 + k;
vel = 28 * amp + 75 + 5 * sin(2 * k);
vel([2 9]) = NaN;
sets{end+1} = makeSet('missing speeds', amp, vel, true(10, 1));

cases = [sets{:}]; %#ok<NASGU>
save(outFile, 'cases', '-v7');
close all
fprintf('Written: %s (%d sets)\n', outFile, numel(sets));
end

% -------------------------------------------------------------------------
function s = makeSet(name, amp, vel, isType)
% Events of the plotted type are "Saccade", the others "OKN".
n = numel(amp);
events = struct('Type', cell(1, n), 'Amp2D', [], 'Max_vel', []);
for e = 1:n
    if isType(e), events(e).Type = 'Saccade'; else, events(e).Type = 'OKN'; end
    events(e).Amp2D   = amp(e);
    events(e).Max_vel = vel(e);
end
r = mainSequencePlot_v12(struct('events', events), 'Saccade');

s = struct;
s.name      = name;
s.amp       = amp(:)';            % what went in
s.vel       = vel(:)';
s.isType    = double(isType(:)');
s.outAmp    = r.amp;              % what MATLAB plotted
s.outVel    = r.vel;
s.isOutlier = double(r.isOutlier);
s.fit       = r.fit;              % [slope intercept], empty when no line
end
