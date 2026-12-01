function make_matlab_reference(v12Folder)
% make_matlab_reference  Write tests/data/matlab_v12_reference.mat.
%
% The Python tests compare their results with this file, so that the Python
% engine is proven to give the same numbers as the MATLAB V12 code.
%
%   make_matlab_reference('H:\My Drive\__eye_gui\Main_gui\V12')
%
% Needs MATLAB with the Signal Processing Toolbox and the V12 folder.
% The recording is made up (no participant data) and is built to be awkward:
% noise, saccades, a pause between trials, a dropped frame, and invalid
% stretches that leave runs of 1, 3, 10, 11 and 12 valid samples.

addpath(v12Folder);
here    = fileparts(mfilename('fullpath'));
outFile = fullfile(here, '..', 'tests', 'data', 'matlab_v12_reference.mat');
if ~exist(fileparts(outFile), 'dir'), mkdir(fileparts(outFile)); end

rng(20261201);
oldVis = get(0, 'DefaultFigureVisible');
set(0, 'DefaultFigureVisible', 'off');
tmpRoot = tempname;
cleanup = onCleanup(@() tidy(oldVis, tmpRoot));

%% the made-up recording --------------------------------------------------
Fs   = 250;
nPer = [700 650 800 500 620 300];           % samples per trial; the last is dropped
nTr  = numel(nPer); Ntot = sum(nPer); edges = [0 cumsum(nPer)];
k = 0:Ntot-1;
t = k / Fs;
t(edges(4)+1:end) = t(edges(4)+1:end) + 0.8;    % pause before trial 4
t(1001:end)       = t(1001:end) + 1/Fs;         % one dropped frame

x = 0.5 + 0.002*randn(1, Ntot);
y = 0.5 + 0.002*randn(1, Ntot);
sacT = [0.6 1.4 2.3 3.1 4.4 5.2 6.5 7.7 8.6 9.9 11.0 12.3 13.5];
for s = 1:numel(sacT)
    dur  = 0.03 + 0.04*rand;
    tau  = min(max((t - sacT(s)) / dur, 0), 1);
    prof = 10*tau.^3 - 15*tau.^4 + 6*tau.^5;
    x = x + (0.3*rand - 0.15) * prof;
    y = y + (0.2*rand - 0.10) * prof;
end
x = x + 0.1 * min(max((t - 9) / 1.5, 0), 1);    % a slow ramp
x = min(max(x, 0.02), 1.15);
y = min(max(y, 0.02), 1.15);
p = 4 + 0.3*sin(2*pi*0.2*t) + 0.01*randn(1, Ntot);

xr = x + 0.01 + 0.002*randn(1, Ntot);
yr = y - 0.005 + 0.002*randn(1, Ntot);
pr = p + 0.1;

bad = false(1, Ntot);
bad(1:3)       = true;                          % recording starts invalid
bad(300:340)   = true;                          % a long blink
bad(900:905)   = true; bad(907:909)   = true;   % leaves a run of 1
bad(1200:1210) = true; bad(1214:1220) = true;   % run of 3
bad(1500:1510) = true; bad(1521:1530) = true;   % run of 10
bad(1700:1705) = true; bad(1717:1725) = true;   % run of 11
bad(2000:2004) = true; bad(2017:2030) = true;   % run of 12
bad(edges(3) + (-2:2)) = true;                  % across a trial boundary
bad(edges(6) - 1:edges(6)) = true;              % recording ends invalid
x(bad) = -1;  y(bad) = -1;  p(bad) = -1;
xr(bad) = -1; yr(bad) = -1; pr(bad) = -1;
xr(2800:2810) = -1; yr(2800:2810) = -1;         % right eye only
y(2500:2503) = -1;                              % y alone
p(2600:2620) = 0;                               % pupil alone

CM = struct('Trial', cell(1, nTr), 'UserVars', cell(1, nTr));
for tr = 1:nTr
    ii = edges(tr)+1:edges(tr+1);
    G = rand(14, numel(ii));                    % the real files have 14 rows
    G(1,:) = x(ii);  G(2,:) = y(ii);  G(3,:) = p(ii);
    G(5,:) = xr(ii); G(6,:) = yr(ii); G(7,:) = pr(ii);
    G(9,:) = 7.3e11 + round(t(ii) * 1e6);       % device time, microseconds
    CM(tr).Trial = tr;
    CM(tr).UserVars.Tobii_Gaze = G;
    CM(tr).UserVars.Note = 'made-up data';
end

%% V12 results ------------------------------------------------------------
cfg = eyeConfig_v12();
cfg.SubjectID = 'Reference'; cfg.DataFile = ''; cfg.Eye = 'left';
cfg.DropLastTrials = 1; cfg.DegConversion = 'atan';
cfg.ZoomWin_s = 2; cfg.WindowOverlap_s = 0; cfg.ResultsRoot = tmpRoot;

ref = struct;
names   = {'atan_left', 'linear_left', 'atan_right'};
changes = {{}, {'DegConversion', 'linear'}, {'Eye', 'right'}};
for v = 1:numel(names)
    c = cfg;
    for q = 1:2:numel(changes{v}), c.(changes{v}{q}) = changes{v}{q+1}; end
    rec = eyeData_Input_v12(c, CM);
    kin = computeKinematics_v12(rec, c);
    r = struct;
    r.t = rec.t; r.x = rec.x; r.y = rec.y; r.p = rec.p;
    r.trialId = rec.trialId; r.SamplingRate = rec.SamplingRate;
    r.x_deg = kin.filt_deg{1}; r.y_deg = kin.filt_deg{2}; r.pupil = kin.filt_deg{3};
    r.vx = kin.velSigned_deg{1}; r.vy = kin.velSigned_deg{2};
    r.speed_x = kin.vel_deg{1}; r.speed_y = kin.vel_deg{2}; r.speed = kin.Total_vdeg;
    r.acc_x = kin.acc_deg{1}; r.acc_y = kin.acc_deg{2}; r.acc = kin.Total_adeg;
    r.gapAfter = double(kin.gapAfter);
    r.ThetaX = kin.Measurements.ThetaX; r.ThetaY = kin.Measurements.ThetaY;
    ref.variants.(names{v}) = r;
end

% event numbers, through the GUI's own data
Fig_H = GUI_eyeEventselection_v12(cfg, CM);
d = guidata(Fig_H);
N = numel(d.t_Vector);
nE = 90;
I1 = randi(N - 1, 1, nE);
I2 = min(N, I1 + randi(150, 1, nE));
A  = randi(3, 1, nE);
sw = 1:10; tmp = I1(sw); I1(sw) = I2(sw); I2(sw) = tmp;      % selected right-to-left
extra = [305 335 1; 320 400 2; 250 320 1; 2600 2620 3; 2495 2510 2; ...
         1 50 1; N-40 N 1; 906 906+40 1; 1211 1213 2; 1340 1360 3];
I1 = [I1 extra(:,1)']; I2 = [I2 extra(:,2)']; A = [A extra(:,3)'];
E = struct;
E.i1 = I1; E.i2 = I2; E.axNum = A;
for e = 1:numel(I1)
    ev = eventMetrics_v12(d, I1(e), I2(e), A(e), 'Saccade', 1);
    E.Time(e,:) = ev.Time;          E.TimeInds(e,:) = ev.TimeInds;
    E.Coordinates(e,:) = ev.Coordinates;
    E.Duration(e) = ev.Duration;    E.Delta(e) = ev.Delta;
    E.AmpX(e) = ev.AmpX;            E.AmpY(e) = ev.AmpY;       E.Amp2D(e) = ev.Amp2D;
    E.AveVelocity(e) = ev.AveVelocity;
    E.Max_vel(e) = ev.Max_vel;      E.Max_acc(e) = ev.Max_acc;
    E.Max_vel_axis(e) = ev.Max_vel_axis; E.Max_acc_axis(e) = ev.Max_acc_axis;
end
ref.events = E;
close(Fig_H);

% window layout, read back from the GUI
wins = [2 0; 2 0.25; 0.5 0.1; 1000 0; 0.004 0; 0.01 0.006; 1.234 0.3];
for w = 1:size(wins, 1)
    c = cfg; c.ZoomWin_s = wins(w,1); c.WindowOverlap_s = wins(w,2);
    Fig_H = GUI_eyeEventselection_v12(c, CM);
    d = guidata(Fig_H);
    b = zeros(d.totalSegments, 2);
    for q = 1:d.totalSegments
        [b(q,1), b(q,2)] = windowBounds_v12(d, q);
    end
    ref.windows(w) = struct('ZoomWin_s', wins(w,1), 'WindowOverlap_s', wins(w,2), ...
        'samplePerwind', d.samplePerwind, 'winStep', d.winStep, ...
        'totalSegments', d.totalSegments, 'bounds', b);
    close(Fig_H);
end

ref.info = sprintf('MATLAB %s, V12 code, written %s', version, char(datetime('now')));
save(outFile, '-v7', 'CM', 'ref');
fprintf('wrote %s (%d samples, %d events, %d window layouts)\n', outFile, N, numel(I1), size(wins, 1));
end

function tidy(oldVis, tmpRoot)
delete(findall(0, 'Type', 'figure', 'Tag', 'EyeEventGUI_v12'));
set(0, 'DefaultFigureVisible', oldVis);
if exist(tmpRoot, 'dir'), rmdir(tmpRoot, 's'); end
end
