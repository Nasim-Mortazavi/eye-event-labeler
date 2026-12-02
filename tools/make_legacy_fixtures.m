function make_legacy_fixtures(v12Folder)
% make_legacy_fixtures  Write the two old-format label files used by the tests.
%
%   tests/data/v11_labels_example.mat   as the V11 GUI saved its labels
%   tests/data/v12_session_example.mat  as the V12 GUI autosaves a session
%
%   make_legacy_fixtures('H:\My Drive\__eye_gui\Main_gui\V12')
%
% Run make_matlab_reference first: the labels are placed on its made-up
% recording (variable CM of tests/data/matlab_v12_reference.mat). No
% participant data is involved.
%
% The V11 file is built with the statements of eyeData_Input_v05,
% plotSegment_v11, pointSelectCallback_v11 and EventCallback_v11, so it has
% what the real files have: the whole recording, GUI handles, MATLAB string
% objects, mouse heights, and the mistakes V11 allowed (a label saved twice,
% one selection in two lists, a right-to-left selection, a zero-length one).
% The V12 file is written by the V12 GUI itself, driven without a mouse.

addpath(v12Folder);
here    = fileparts(mfilename('fullpath'));
dataDir = fullfile(here, '..', 'tests', 'data');
loaded  = load(fullfile(dataDir, 'matlab_v12_reference.mat'), 'CM');
CM      = loaded.CM;

oldVis  = get(0, 'DefaultFigureVisible');
set(0, 'DefaultFigureVisible', 'off');
tmpRoot = tempname;
mkdir(tmpRoot);
oldDir  = cd(tmpRoot);       % V12 autosaves below the current folder (see cfg.ResultsRoot)
cleanup = onCleanup(@() tidy(oldVis, tmpRoot, oldDir));

%% ---------------------------------------------------------------- V11 file
% eyeData_Input_v05: the last TWO trials are left out
CMData   = CM;
NoTrials = length(CMData) - 1;
UserVars = [CMData.UserVars];
GazeStruct = struct('Tobii_Gaze', {UserVars(1:NoTrials).Tobii_Gaze});
ZoomWin  = 2;
x_Vector = []; y_Vector = []; p_Vector = []; t_Vector = [];
baseline = GazeStruct(1).Tobii_Gaze(9, 1);
for TrCtr = 1:length(GazeStruct) - 1
    tmpGaze = GazeStruct(TrCtr).Tobii_Gaze;
    x_plot = tmpGaze(1, :); y_plot = tmpGaze(2, :); p_plot = tmpGaze(3, :);
    x_plot(x_plot < 0) = nan;
    y_plot(y_plot < 0) = nan;
    t_plot = (tmpGaze(9, :) - baseline) / 1e6;
    x_Vector = [x_Vector, x_plot]; y_Vector = [y_Vector, y_plot]; %#ok<AGROW>
    p_Vector = [p_Vector, p_plot]; t_Vector = [t_Vector, t_plot]; %#ok<AGROW>
end
SamplingRate  = 1 / mean(diff(t_plot));
samplePerwind = ZoomWin * SamplingRate;

% GUI_eyeEventselection_v11: the struct kept with guidata, handles included
Fig_H = figure;
data = struct();
data.h_Text = uicontrol('Parent', Fig_H, 'Style', 'text', 'String', 'Selected Points:');
data.h_Next = uicontrol('Parent', Fig_H, 'Style', 'pushbutton', 'String', 'Next');
data.h_Prop = uicontrol('Parent', Fig_H, 'Style', 'text', 'String', 'Properties:');
data.h_Back = uicontrol('Parent', Fig_H, 'Style', 'pushbutton', 'String', 'Back');
data.selectedPoints = {};
data.saccadePoints = {}; data.smoothPoints = {}; data.oknPoints = {};
data.saccsmoothPoints = {}; data.fixationPoints = {}; data.noisePoints = {};
data.history = {}; data.plotHandles = {}; data.newPoint = {};
data.x_Vector = x_Vector; data.y_Vector = y_Vector;
data.p_Vector = p_Vector; data.t_Vector = t_Vector;
data.Output_seg = struct;
data.CurrInd = 3;
data.Measurements = struct;
data.Measurements.MonitorWidth_cm = 54;
data.Measurements.MonitorHeight_cm = 30;
data.Measurements.EyeMonitorDistance_cm = 50;
data.Measurements.ThetaX = rad2deg(2*atan(54 / (2*50)));
data.Measurements.ThetaY = rad2deg(2*atan(30 / (2*50)));
data.coords_plot = {x_Vector, y_Vector, p_Vector};
data.samplePerwind = round(samplePerwind);
data.totalSegments = ceil(length(x_Vector) / data.samplePerwind);
for axCtr = 1:3
    data.ax{axCtr} = axes('Parent', Fig_H);
end

% plotSegment_v11: filtered traces and velocities
ThetaX = rad2deg(2*atan(54 / (2*58)));
ThetaY = rad2deg(2*atan(30 / (2*58)));
filtered_deg = [sgolayfilt(x_Vector, 2, 11) * ThetaX; ...
                sgolayfilt(y_Vector, 2, 11) * ThetaY; t_Vector]';
for qCtr = 1:2
    tmp_vel_diff = conv(filtered_deg(:, qCtr), 0.5 * [1 0 -1], 'valid');
    tmp_tim_diff = conv(filtered_deg(:, 3), 0.5 * [1 0 -1], 'valid');
    Vel_deg(:, qCtr) = [abs(tmp_vel_diff) ./ tmp_tim_diff; 0]; %#ok<AGROW>
    tmp_ac_diff = conv(Vel_deg(:, qCtr), 0.5 * [1 0 -1], 'valid');
    Acc_deg(:, qCtr) = [abs(tmp_ac_diff) ./ tmp_tim_diff(1:end-1, :); 0]; %#ok<AGROW>
end
data.filt_deg = {filtered_deg(:, 1)', filtered_deg(:, 2)', sgolayfilt(p_Vector, 2, 11)};
data.vel_deg  = {Vel_deg(:, 1)', Vel_deg(:, 2)'};
data.acc_deg  = {Acc_deg(:, 1)', Acc_deg(:, 2)'};
data.t_axis   = t_Vector;

% the labels: {button, [first click; second click] in seconds, plot}
labels = { ...
    'Saccade',  [0.58; 0.68],    1; ...   % 1  ordinary
    'Saccade',  [1.38; 1.47],    1; ...   % 2  ordinary
    'Saccade',  [0.58; 0.68],    1; ...   % 3  the same selection saved twice
    'Smooth',   [9.50; 10.30],   1; ...   % 4  after the pause between trials
    'Fixation', [3.40; 4.20],    2; ...   % 5  on the y plot
    'Saccade',  [2.36; 2.28],    2; ...   % 6  selected right to left
    'Smooth',   [1.38; 1.47],    1; ...   % 7  selection 2 again, other button
    'OKN',      [5.00; 5.0004],  1; ...   % 8  both clicks on one sample
    'OKN',      [6.40; 6.60],    1; ...   % 9  ordinary
    'Noise',    [1.20; 1.35],    1; ...   % 10 inside the blink: no valid data
    'Fixation', [-0.50; 0.20],   1};      % 11 first click left of the recording
for k = 1:size(labels, 1)
    data = addV11Label(data, labels{k, :});
end

v11File = fullfile(dataDir, 'v11_labels_example.mat');
warnState = warning('off', 'MATLAB:Figure:FigureSavedToMATFile');
save(v11File, 'data');                       % as V11 did: default format
warning(warnState);
close(Fig_H);
fprintf('wrote %s (%d samples, %d labels)\n', v11File, numel(t_Vector), size(labels, 1));

%% ---------------------------------------------------------------- V12 file
cfg = eyeConfig_v12();
cfg.SubjectID = 'Reference'; cfg.DataFile = ''; cfg.Eye = 'left';
cfg.DataVarName = 'CM';        % not the V12 default, which names a real subject
cfg.DropLastTrials = 1; cfg.DegConversion = 'atan';
cfg.ZoomWin_s = 2; cfg.WindowOverlap_s = 0;
cfg.ResultsRoot = 'Results';   % relative: the file is published, so no path of this computer

Fig_H = GUI_eyeEventselection_v12(cfg, CM);
steps = { ...                              % {window, first click, second click, plot, button}
    1, 0.58,  0.68, 1, 'Saccade'; ...
    2, 2.60,  3.40, 3, 'Fixation'; ...     % on the pupil plot
    4, 7.66,  7.78, 2, 'Smooth'; ...
    4, 7.66,  7.78, 2, 'Saccade'; ...      % relabelled: still one label
    5, 9.50, 10.30, 1, 'Smooth'};
for k = 1:size(steps, 1)
    showWindow_v12(Fig_H, steps{k, 1});
    pointSelectCallback_v12(Fig_H, [], steps{k, 4}, steps{k, 2});
    pointSelectCallback_v12(Fig_H, [], steps{k, 4}, steps{k, 3});
    EventCallback_v12(findobj(Fig_H, 'Type', 'uicontrol', 'Tag', steps{k, 5}));
end
d = guidata(Fig_H);
v12File = fullfile(dataDir, 'v12_session_example.mat');
copyfile(d.sessionFile, v12File, 'f');
fprintf('wrote %s (%d samples, %d labels, window %d)\n', v12File, ...
    numel(d.t_Vector), numel(d.events), d.CurrInd);
close(Fig_H);
end

% -------------------------------------------------------------------------
function data = addV11Label(data, buttonTag, Tt, axCtr)
% pointSelectCallback_v11 (two ginput clicks) followed by EventCallback_v11
f_Strs = ["X_ax", "Y_ax", "Pupil"];
coord  = [0.31; 0.74];                     % mouse height of the two clicks
if numel(data.history) >= 10
    data.history(1) = [];
end
data.history{end+1} = data.selectedPoints;

t_Inds = [];
for tCtr = 1:size(Tt, 1)
    [~, t_Inds(tCtr, :)] = min(abs(data.t_Vector - Tt(tCtr))); %#ok<AGROW>
end
duration  = abs(Tt(1) - Tt(2));
delta_deg = coord(2) - coord(1);
data.selectedPoints{end+1} = struct('Time', Tt, 'Coordinates', coord, ...
    'SelectedAxStr', f_Strs(axCtr), 'TimeInds', t_Inds, 'SelectedAxNum', axCtr, ...
    'Duration', duration, 'Max_vel', [], 'Max_acc', [], 'Delta', delta_deg);

selection = data.selectedPoints{end};
span = selection.TimeInds(1):selection.TimeInds(2);
selection.Max_vel = max(data.vel_deg{axCtr}(span), [], 'omitnan');
selection.Max_acc = max(data.acc_deg{axCtr}(span), [], 'omitnan');
selection.eventDuration = selection.Time(2) - selection.Time(1);
selection.AveVelocity = (selection.Coordinates(2) - selection.Coordinates(1)) ...
    / abs(selection.Time(2) - selection.Time(1));

listName = [lower(buttonTag) 'Points'];
data.(listName) = [data.(listName), selection];
data.(['last' buttonTag 'Index']) = length(data.(listName));
data.Tag = buttonTag;
data.selectedPoints{end}.Max_vel = selection.Max_vel;
data.selectedPoints{end}.Max_acc = selection.Max_acc;
end

function tidy(oldVis, tmpRoot, oldDir)
delete(findall(0, 'Type', 'figure', 'Tag', 'EyeEventGUI_v12'));
set(0, 'DefaultFigureVisible', oldVis);
cd(oldDir);
if exist(tmpRoot, 'dir'), rmdir(tmpRoot, 's'); end
end
