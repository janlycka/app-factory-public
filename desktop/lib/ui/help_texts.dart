// M23 H2 (docs/milestones/M23.criteria.md): every help text in one place, keyed by topic.
// To add one: a value in [HelpTopic] and its case in [helpText] (the switch has no default,
// so the analyzer names a topic without a text). Plain words, short sentences; say only
// what the engine does.

enum HelpTopic {
  // Apps and the dashboard (M23 Task 3 and H1).
  appIcon,
  makeIcon,
  appsList,
  appsActions,
  dashboardTodo,
  dashboardRecentApps,
  dashboardUsage,
  dashboardRecentRuns,
  dashboardBoard,
  metricRuns,
  metricDelivered,
  metricCost,
  metricUnknownCost,
  metricLocalCalls,
  metricTokens,
  metricMedian,
  metricAppsRules,
  metricCostEuro,
  metricApps,
  metricRules,
  // M37 D5, D7: the Dashboard sidebar's Vendors and Working hours.
  metricVendors,
  metricWorkingHours,
  // M49 L2: the sidebar's Waiting tile.
  dashboardWaiting,
  bell,
  newIdea,
  systemNotifications,
  darkMode,
  // The app page, the follow-up pages and the pitch viewer (M23 Task 4).
  appOverview,
  appFacts,
  appFollowUp,
  addFeature,
  reportBug,
  pitch,
  runApp,
  installOnPhone,
  appTodo,
  appRuns,
  pitchPresent,
  pitchDownload,
  pitchShare,
  pitchDrawAgain,
  // The spec approval, page 1 (M23 Task 5).
  specGlance,
  specTldr,
  specSaid,
  specImplied,
  specGaps,
  specText,
  specQuestions,
  specChart,
  specNext,
  // The spec approval, page 2.
  specLayouts,
  specAdjust,
  specOverrides,
  specCriteria,
  specLeftOut,
  specBuildAs,
  specBuilder,
  specRecheck,
  specApprove,
  specReject,
  // The result approval and Try it on a device.
  resultChecks,
  resultCriteria,
  resultFindings,
  resultOverridden,
  resultAssumptions,
  resultCost,
  resultDetails,
  resultUnseen,
  resultAccept,
  resultCorrect,
  tryOnDevice,
  devicesRefresh,
  deviceInstall,
  wifiConnect,
  // A run and its Details.
  runStatus,
  runCriteriaProgress,
  runWhatHappened,
  runDetails,
  detailsStages,
  detailsTrace,
  detailsDiagram,
  detailsSequence,
  detailsStageLog,
  // Runs, phone ideas, trust.
  runsList,
  phoneIdeas,
  phoneIdeasNew,
  trust,
  // M26 Task 3 and 4: Apps' ribbon, search and one (i) per kind of action button.
  checkNow,
  appsLayout,
  search,
  statusColors,
  actionSpec,
  actionResult,
  actionResume,
  actionRequest,
  actionRule,
  actionPitch,
  actionSetup,
  // Inbox, the rulebook and the rule dialogs.
  inbox,
  ruleDecision,
  ruleEdit,
  ruleScope,
  ruleCheckedFrom,
  ruleReject,
  rulebook,
  rulebookScope,
  rulebookStatus,
  ruleNearest,
  ruleHistory,
  ruleRetire,
  // Settings.
  settingsApp,
  settingsConnection,
  setupChecklistLink,
  viewLevel,
  settingsMode,
  modelServer,
  builderModel,
  lightModel,
  imageModel,
  testConnection,
  stageModels,
  // The setup checklist, one per row.
  setupChecklist,
  setupModel,
  setupIdeas,
  setupToken,
  setupBrowser,
  setupPhone,
  setupOutside,
  setupFlutter,
  setupRefresh,
  // M34 D6, D7: the production line.
  productionLine,
  // M36 T1: the To-dos page and its two columns; A1: the live accounts as compact cards.
  todos,
  todoList,
  requests,
  dashboardLive,
  // M40 R1: the running processes under Live.
  dashboardRunning,
  // M51 P1: the Processes heading under Usage when nothing runs.
  dashboardProcesses,
}

/// A help card: [title] (the card's heading when the (i) gives none), [body] (two to four
/// sentences: what this is, what to do here) and an optional [example].
class HelpText {
  const HelpText(this.title, this.body, [this.example]);

  final String title;
  final String body;
  final String? example;
}

/// The words for the icon placeholder (H1), quoted by the criteria.
const iconNotYetWords =
    'The icon appears when the app is finished: App Factory draws it after the build '
    'passes its checks.';

HelpText helpText(HelpTopic topic) => switch (topic) {
  HelpTopic.appIcon => const HelpText('App icon', iconNotYetWords),
  HelpTopic.makeIcon => const HelpText(
    'Make an icon',
    'Opens a feature request with the words already written. When you send it, a new run '
        'starts: you approve its spec as usual, the build runs, and App Factory draws the '
        'icon after the checks pass. It costs what a small feature costs.',
  ),
  HelpTopic.appsList => const HelpText(
    'Apps',
    'Every app, the most recently changed first. Each card shows its state, how many runs '
        'it had and how many things wait for you there. Click a card to open the app.',
  ),
  HelpTopic.appsActions => const HelpText(
    'Waiting for you',
    'What this app waits for. Each button opens the page where you do it in one click.',
    'Answer the spec: the spec approval of the run that waits for it.',
  ),
  HelpTopic.dashboardTodo => const HelpText(
    'To do',
    'Everything that waits for you: a spec to answer, a result to approve, a stopped run '
        'to resume, a request from the phone, a proposed rule, a pitch to look at or a '
        'setup step. Each button opens the page where you do it. The list updates when '
        'the engine reports a change and at least every 15 seconds.',
  ),
  HelpTopic.dashboardRecentApps => const HelpText(
    'Recent apps',
    'The three apps that changed most recently. Click one to see its runs and what it '
        'waits for. "Show all" opens Apps.',
  ),
  HelpTopic.dashboardRecentRuns => const HelpText(
    'Recent runs',
    'The 3 runs started last, newest first, with how each stands now. Click one to see '
        'what happened in it. "Show all" opens Runs.',
  ),
  // M48 H1 (Jan): the trend charts are called "Trends".
  HelpTopic.dashboardUsage => const HelpText(
    'Trends',
    // M39 T3: the four measures; M38 M2: no explanation under the tiles, it is here.
    'Four measures of the last 12 finished runs (delivered or stopped), oldest on the left '
        'and the latest ringed, in real units: Tokens per delivered app, the input and output '
        'tokens the models reported for a delivered run (a call that reported none adds '
        'nothing); Delivered rate, at each run the share delivered of the last 5 finished runs; '
        'Minutes per run, wall-clock from start to finish, time waiting for you included; Fix '
        'rounds per run, the builds after the first, one for each time the review sent the build '
        'back (a retry is not a round). Lower is better except for the delivered rate. The '
        'dashed line is last week\'s median, and the line under each value is the change '
        'against it, green when better and red when worse. Per week draws one point per week, '
        'its median, over the last 6 weeks (Monday to Sunday).',
  ),
  // M48 H2 (Jan): the board's section is called "Usage" (the live model mode keeps its name).
  HelpTopic.dashboardBoard => const HelpText(
    'Usage',
    'What your AI accounts have left and what is running on this computer, from the board '
        'script named in FACTORY_BOARD_SCRIPT. Each bar is the share left of the tightest '
        'window; the tick is the reserve held back. Read every 5 seconds while the Dashboard '
        'is open. The engine only shows it: nothing on the board changes a run.',
  ),
  HelpTopic.metricRuns => const HelpText(
    'Runs this week',
    'Runs started in the last 7 days, and how many of them were delivered or stopped.',
  ),
  HelpTopic.metricDelivered => const HelpText(
    'Delivered',
    'Of the runs that ended in the last 30 days, the share that ended delivered.',
  ),
  HelpTopic.metricCost => const HelpText(
    'Cost',
    'What the model calls cost today, in the last 7 days and in the last 30 days, as the '
        'servers reported it.',
  ),
  HelpTopic.metricUnknownCost => const HelpText(
    'Unknown cost',
    'Calls whose server reported no cost. They are not counted as \$0: their cost is '
        'unknown, and the run\'s cost cap counts them at a worst-case estimate.',
  ),
  HelpTopic.metricLocalCalls => const HelpText(
    'Your own server',
    'How many of this week\'s model calls went to a server on this computer or your local '
        'network, out of all model calls.',
  ),
  HelpTopic.metricTokens => const HelpText(
    'Tokens',
    'The tokens the model calls of the last 7 days used, as the servers reported them.',
  ),
  HelpTopic.metricMedian => const HelpText(
    'Median run time',
    'The middle run time of the runs that ended in the last 30 days: half took less, '
        'half took more.',
  ),
  HelpTopic.metricAppsRules => const HelpText(
    'Apps and rules',
    'Apps: every app App Factory has made or is making. Approved rules: the rules the '
        'review may cite. A rule counts only after you approve it.',
  ),
  HelpTopic.metricCostEuro => const HelpText(
    'Cost',
    'What the model calls of the last 30 days cost, as the servers reported it, with today '
        'and the last 7 days under it. Shown in euro: converted from US dollars at '
        'FACTORY_EUR_PER_USD in the engine\'s settings (default 0.92). Calls whose server '
        'reported no cost are not counted as 0: "+ unknown" says there were some.',
  ),
  HelpTopic.metricApps => const HelpText(
    'Apps',
    'Every app App Factory has made or is making.',
  ),
  HelpTopic.metricRules => const HelpText(
    'Rules',
    'The approved rules: the rules the review may cite. A rule counts only after you '
        'approve it.',
  ),
  HelpTopic.metricVendors => const HelpText(
    'Vendors',
    'This week\'s tokens split by who made the model, read from each call\'s model name: '
        'Claude, Codex (OpenAI), Grok, or Own for anything else, such as your own server. '
        'The centre shows the largest share.',
  ),
  HelpTopic.dashboardWaiting => const HelpText(
    'Waiting',
    'Apps on the production line that are not building: waiting for an answer from you '
        '(such as approving a spec), or interrupted and waiting to be resumed. Each app '
        'counts once, by its latest run.',
  ),
  HelpTopic.metricWorkingHours => const HelpText(
    'Working hours',
    'How long the factory has worked, all time: every run\'s time from its start to its '
        'end, added up (a run still going counts to now). The record keeps no breaks inside '
        'a run, so time a run waited for you between start and end counts too. "This '
        'week" counts the last 7 days only.',
  ),
  HelpTopic.bell => const HelpText(
    'Things to do',
    'The number on the bell is how many things wait for you. Click it to see them; each '
        'opens its page. With "System notifications" on in Settings, a new one also shows '
        'as a desktop notification.',
  ),
  HelpTopic.newIdea => const HelpText(
    'New idea',
    'Say what the app should do, in your own words: type it in Raw, or click the mic and '
        'speak (the words are written down on this computer). Shape begins a run: App '
        'Factory writes a spec from the idea and shows it in Brief, where you can change it. '
        'Send approves the spec; nothing is built before that.',
    'A speedometer that shows my speed in km/h and keeps a log of my trips.',
  ),
  HelpTopic.systemNotifications => const HelpText(
    'System notifications',
    'When on, each new thing to do also shows as a desktop notification, once per '
        'session. It needs notify-send (on Ubuntu, the package libnotify-bin). Without '
        'it, only the bell counts them.',
  ),
  HelpTopic.darkMode => const HelpText(
    'Dark mode',
    'When on, the white sheets and cards turn dark ink with light text. The navy page and '
        'the glass stay as they are. It applies at once and is kept for the next start.',
  ),
  HelpTopic.appOverview => const HelpText(
    'TL;DR',
    'The app in two sentences, and the main thing a user does with it, step by step. '
        'Both come from the app\'s latest spec that has an overview.',
  ),
  HelpTopic.appFacts => const HelpText(
    'About this app',
    'What kind of app it is, when it was last delivered, what all its runs cost together '
        'and the commit of the delivered version in the app\'s repository. A cost that a '
        'server did not report is unknown, never \$0.',
  ),
  HelpTopic.appFollowUp => const HelpText(
    'Ask for a feature or a fix',
    'A change to this app is a new run in the same folder. It writes a spec first, and '
        'nothing is built until you approve it. Possible once the app is delivered and no '
        'build of it is running.',
  ),
  HelpTopic.addFeature => const HelpText(
    'Add a feature',
    'Say in your own words what the app should also do. Send starts a run that writes a '
        'spec for the change and waits for your approval before it builds.',
    'Show the speed in miles per hour as well.',
  ),
  HelpTopic.reportBug => const HelpText(
    'Report a bug',
    'Say what goes wrong and when. Send starts a fix run: it writes a spec for the fix and '
        'waits for your approval before it builds.',
    'The trip log is empty after I restart the app.',
  ),
  HelpTopic.pitch => const HelpText(
    'Pitch',
    'A two-page PDF about the app: the app at a glance, and how its parts fit together. '
        'The builder\'s model draws it, so it costs money, within a cap. The PDF is '
        'committed to the app\'s repository under docs/pitch; nothing is pushed.',
  ),
  HelpTopic.runApp => const HelpText(
    'Run',
    'Starts the delivered app on this computer. A web app opens in your browser. A phone '
        'app is installed on the App Factory emulator, which opens in its own window. '
        'Nothing starts until you press Run.',
  ),
  HelpTopic.installOnPhone => const HelpText(
    'Install on your phone',
    'Shows the phones that can take the app now: over USB debugging or Wi-Fi debugging. '
        'Each Install is its own press; nothing is installed unasked.',
  ),
  HelpTopic.appTodo => const HelpText(
    'To do',
    'What this app waits for: a spec to answer, a result to approve, a stopped run to '
        'resume, a request from the phone or a pitch to look at. Each button opens the '
        'page where you do it.',
  ),
  HelpTopic.appRuns => const HelpText(
    'Runs',
    'Every run of this app, the newest first: the first idea, then each feature and fix. '
        'Click one to see its stages, cost and result.',
  ),
  HelpTopic.pitchPresent => const HelpText(
    'Present',
    'Shows one page at a time on the whole window. The arrow keys, the space bar or a '
        'click move between pages; a click on the left half goes back. Esc leaves.',
  ),
  HelpTopic.pitchDownload => const HelpText(
    'Download',
    'Saves the PDF in your Downloads folder as <app>-pitch.pdf. An existing file is never '
        'replaced: the new one gets -2, -3 and so on.',
  ),
  HelpTopic.pitchShare => const HelpText(
    'Share',
    'Saves the PDF in Downloads first, then either copies it to the clipboard as a file '
        '(paste it into a chat or a mail) or shows it in the file manager. Copying needs '
        'wl-copy or xclip.',
  ),
  HelpTopic.pitchDrawAgain => const HelpText(
    'Draw again',
    'Draws a new pitch from the app as it is now. It costs money again, within the same '
        'cap, and replaces the old pages in a new commit.',
  ),
  // The spec approval, page 1.
  HelpTopic.specGlance => const HelpText(
    'The app at a glance',
    'The main thing a user does with the app, as a row of steps. Click it to see the '
        'whole chart under How it works.',
  ),
  HelpTopic.specTldr => const HelpText(
    'TL;DR',
    'The app in two sentences, written when App Factory shaped the spec. It is not '
        'redrawn when you edit the spec text below.',
  ),
  HelpTopic.specSaid => const HelpText(
    'What your idea said',
    'The points App Factory took from your idea as you said them. Check that nothing '
        'you said is missing or wrong.',
  ),
  HelpTopic.specImplied => const HelpText(
    'What it implies',
    'What App Factory added because your idea seems to need it, though you did not say '
        'it. If one is wrong, change it in the spec text.',
    'A speedometer implies that the app asks for the phone\'s location.',
  ),
  HelpTopic.specGaps => const HelpText(
    'Gaps',
    'What the idea leaves open. Shaping filled each gap with the most likely choice and '
        'says here which one it took. To decide one yourself, change the spec text or '
        'answer the questions.',
  ),
  HelpTopic.specText => const HelpText(
    'Spec',
    'The text the build follows. Click into it to edit it; Approve sends your edited '
        'version. Nothing is built until you approve it.',
  ),
  HelpTopic.specQuestions => const HelpText(
    'Questions',
    'Up to three things App Factory wants to know before it builds. Answer the ones you '
        'can; an empty field is left out. Your answers go with the spec when you approve.',
  ),
  HelpTopic.specChart => const HelpText(
    'How it works',
    'A chart of the app drawn from the spec as shaped. Each box is a screen, something '
        'you do, something stored or something outside the app; arrows show what leads to '
        'what. Edits to the spec text are not in it.',
  ),
  HelpTopic.specNext => const HelpText(
    'Next',
    'Goes to the second page: layouts, rules, how the build is checked and who builds '
        'it. Next sends nothing; only Approve on that page approves the spec. Back keeps '
        'your edits.',
  ),
  // The spec approval, page 2.
  HelpTopic.specLayouts => const HelpText(
    'Layouts',
    'Rough sketches of the main screen. Click one to pick it; Approve sends the pick with '
        'the spec. Without a pick the build has no layout to follow.',
  ),
  HelpTopic.specAdjust => const HelpText(
    'Adjust',
    'Say in one line what to change in the picked layout, and Adjust redraws it. Only the '
        'layout changes: edits to the spec are not kept, so make them after. The line '
        'under the field says how many adjusts are left.',
    'Put the speed in the middle, larger.',
  ),
  HelpTopic.specOverrides => const HelpText(
    'Overrides',
    'Rules from your rulebook that this spec asks to set aside, each with its reason. A '
        'checked rule is not applied in this run, only in this one. Uncheck it to keep '
        'the rule.',
  ),
  HelpTopic.specCriteria => const HelpText(
    'How the build is checked',
    'Each criterion is a check that runs on the build. The build is done when every '
        'checked criterion passes, not when the builder says so. Uncheck one to leave it '
        'out.',
    'Shows the speed in km/h within a second of starting.',
  ),
  HelpTopic.specLeftOut => const HelpText(
    'Left out',
    'Criteria from the spec that App Factory cannot check by itself, with the reason. '
        'They are not part of the build\'s checks; look at them yourself in the result.',
    'Feels calm to use.',
  ),
  HelpTopic.specBuildAs => const HelpText(
    'Build as',
    'The kind of app this spec was made for: a small web app or an Android phone app. '
        'It comes from the idea and cannot be switched here. For the other kind, start '
        'a new idea and say so.',
  ),
  HelpTopic.specBuilder => const HelpText(
    'Builder',
    'Who writes the code. The built-in builder works only inside the app\'s folder and '
        'runs only checks from a fixed list. An outside builder (Claude Code or OpenCode, '
        'if installed) shows a warning when you pick it. Whoever builds, the criteria '
        'decide when the build is done.',
  ),
  HelpTopic.specRecheck => const HelpText(
    'Check again',
    'A phone app needs this computer ready to build it and an outside builder. After you '
        'fixed what is missing, Check again asks the engine once more. Your edits on this '
        'page are kept.',
  ),
  HelpTopic.specApprove => const HelpText(
    'Approve',
    'Sends the spec as edited, your answers, the picked layout, the checked rules and '
        'criteria and the builder, and the build starts. Nothing was built before this. '
        'The run stops when it reaches its caps on steps, time or cost.',
  ),
  HelpTopic.specReject => const HelpText(
    'Reject',
    'Stops the run here: nothing is built. To try again, start a new idea with what was '
        'missing.',
  ),
  // The result approval and Try it on a device.
  HelpTopic.resultChecks => const HelpText(
    'Checks',
    'The checks App Factory ran on the build, from a fixed list. Only the failed ones '
        'are shown here; the passed ones are under Details.',
    'loads: the page opens without errors.',
  ),
  HelpTopic.resultCriteria => const HelpText(
    'Criteria',
    'Each criterion you kept in the spec: passed, failed with what went wrong, or not '
        'run. These decide whether the build is done.',
  ),
  HelpTopic.resultFindings => const HelpText(
    'Review findings',
    'What the review found in the build that goes against an approved rule. Each finding '
        'names its rule; a finding that cites no approved rule is dropped. "Found by code" '
        'means the rule\'s pattern matched in the code.',
  ),
  HelpTopic.resultOverridden => const HelpText(
    'Rules this run did not apply',
    'The rules you let the spec set aside when you approved it. The review did not hold '
        'the build to them in this run.',
  ),
  HelpTopic.resultAssumptions => const HelpText(
    'The builder\'s assumptions',
    'Choices the builder made where the spec was silent. If one is wrong, say so with '
        'Correct.',
    'Assumed the speed is shown in km/h.',
  ),
  HelpTopic.resultCost => const HelpText(
    'Cost',
    'What this run\'s model calls cost so far, as the servers reported it. A cost that a '
        'server did not report is unknown, never \$0.',
  ),
  HelpTopic.resultDetails => const HelpText(
    'Details',
    'The passed checks, the checks run for information only, how many findings were '
        'dropped and what the checks told the builder. The button opens the run\'s stages '
        'and every model call.',
  ),
  HelpTopic.resultUnseen => const HelpText(
    'What App Factory could not see',
    'An outside builder works on its own, so some of what it did is hidden from App '
        'Factory. This list says what. The checks and criteria still ran on the result.',
  ),
  HelpTopic.resultAccept => const HelpText(
    'Accept',
    'Delivers the app as it is: App Factory commits it in the app\'s own folder. Nothing '
        'is pushed or published. Later changes go through Add a feature or Report a bug.',
  ),
  HelpTopic.resultCorrect => const HelpText(
    'Or correct it',
    'Say what should change and why. Correct does not rebuild this app: it is delivered '
        'as it is, and your correction becomes a proposed rule in the Inbox. Once you '
        'approve that rule, later reviews can cite it.',
    'What: buttons are too small. Why: I use the app while cycling.',
  ),
  HelpTopic.tryOnDevice => const HelpText(
    'Try it on a device',
    'The devices that can take this phone app now: the App Factory emulator and your own '
        'phones over USB or Wi-Fi debugging. Nothing is installed until you press '
        'Install.',
  ),
  HelpTopic.devicesRefresh => const HelpText(
    'Refresh',
    'Looks for devices again. Press it after you plug in a phone or turn on its '
        'debugging.',
  ),
  HelpTopic.deviceInstall => const HelpText(
    'Install',
    'Builds the app for this device, installs it and starts it. Each App Factory app has '
        'its own id, so apps sit side by side and installing an app again updates it. Only '
        'two apps built before apps had their own ids share one: App Factory asks before one '
        'replaces the other.',
  ),
  HelpTopic.wifiConnect => const HelpText(
    'Connect over Wi-Fi',
    'Type the address and port the phone shows under Wireless debugging, then Connect. '
        'Only addresses on your local network are taken. Pair the phone once in a '
        'terminal first.',
    '192.168.1.20:5555',
  ),
  // A run and its Details.
  HelpTopic.runStatus => const HelpText(
    'Status',
    'Where the run is: its state on the coloured chip (the same colour as its card on '
        'Runs), the stage it is in now and what it cost so far. A stopped run also says '
        'why, for example a cap it reached.',
  ),
  HelpTopic.runCriteriaProgress => const HelpText(
    'Criteria',
    'While the build and its checks run: how many of the spec\'s criteria pass so far. '
        'The build is done when all of them pass.',
  ),
  HelpTopic.runWhatHappened => const HelpText(
    'What happened',
    "This run as a line, newest first: each stage's start (with how it ended), the "
        'approvals, layout picks, stops, resumes and the finish. The ringed dot is where '
        'the run is now. Every step in full is in Details.',
  ),
  HelpTopic.runDetails => const HelpText(
    'Details',
    'The run\'s mechanics, shown beside this column: Stages has the stage diagram, the '
        'order the stages ran in and the full stage log; Trace has every model call and '
        'tool call with its cost.',
  ),
  HelpTopic.detailsStages => const HelpText(
    'Stages',
    'The run\'s stages as a diagram and, under it, the order they ran in. It updates '
        'while the run goes on.',
  ),
  HelpTopic.detailsTrace => const HelpText(
    'Trace',
    'One row per model call and tool call: when, in which stage, the model, tokens, time '
        'taken, cost and outcome. A cost the server did not report reads "unknown", '
        'never \$0.',
  ),
  HelpTopic.detailsDiagram => const HelpText(
    'Flow',
    'The stages as boxes, arrows showing what follows what. The stage running now is '
        'filled; a finished one shows its time, cost and outcome.',
  ),
  HelpTopic.detailsSequence => const HelpText(
    'Sequence',
    'Under the flow, one line down from each stage and one arrow per stage started, the '
        'oldest at the top. An arrow that points left is a step back, such as a fix round '
        'from the review to the build.',
  ),
  HelpTopic.detailsStageLog => const HelpText(
    'Stage log',
    'Every stage event of the run as a list, newest first, with its time.',
  ),
  // Runs, phone ideas, trust.
  // M48 N1, T2: the runs as a table; no "New run" (a run starts from New idea).
  HelpTopic.runsList => const HelpText(
    'Runs',
    'Every run in a table: one pass from an idea, a feature or a fix to a delivered app, '
        'with its state, stage, dates and cost. Click a heading to order by it, again to '
        'reverse. Click a run to follow it; a new run starts from New idea.',
  ),
  HelpTopic.phoneIdeas => const HelpText(
    'Ideas from the phone',
    'Ideas you send from App Factory\'s phone app arrive through your ideas repository. '
        'The engine checks it now and then; Check now asks at once. When it "starts runs '
        'by itself", each run still waits for your approval of the spec.',
  ),
  HelpTopic.phoneIdeasNew => const HelpText(
    'New ideas from the phone',
    'Ideas that came in and have no run yet. Start begins a run from one; it writes a '
        'spec and waits for your approval.',
  ),
  HelpTopic.trust => const HelpText(
    'Trust',
    'Per kind of app: how often you picked the first layout and accepted the result '
        'without a correction. The number is the lower of the two, shown once there are '
        'five of each. It is shown only: every build still waits for your approvals.',
  ),
  HelpTopic.checkNow => const HelpText(
    'Check now',
    'Asks your ideas repository for new ideas from the phone at once, instead of waiting '
        'for the next regular check.',
  ),
  HelpTopic.appsLayout => const HelpText(
    'List, grid or table',
    'The list shows each app as a card with its state, runs and what waits for you. '
        'The grid shows only icons and names, like a phone\'s home screen; a number on an '
        'icon says how many things wait for you there. The table shows one row per app with '
        'its state, runs, last run, cost, kind and start date; click a heading to sort by it. '
        'The choice is kept for the next start.',
  ),
  HelpTopic.search => const HelpText(
    'Search',
    'Type a few words to see only what matches, the best match first. The engine searches '
        'by keywords and, when an embedding model is set up, by meaning. Clear the field to '
        'see everything again.',
    'timer for the kitchen',
  ),
  HelpTopic.statusColors => const HelpText(
    'Colours',
    'A card\'s colour says its state: green done, blue needs you, yellow building, red '
        'stopped, grey retired. This line names only the colours on this page.',
  ),
  HelpTopic.actionSpec => const HelpText(
    'Answer the spec',
    'A run wrote a spec from the idea and waits for you. The button opens the spec '
        'approval: read it, answer its questions, then approve or reject it. Nothing is '
        'built before you approve.',
  ),
  HelpTopic.actionResult => const HelpText(
    'Approve the result',
    'The build finished and its checks ran. The button opens the result approval: try '
        'the app, read the report, then accept it or say what to correct.',
  ),
  HelpTopic.actionResume => const HelpText(
    'Resume the run',
    'The run stopped, at a limit or on an error, with its state saved. The button resumes '
        'it where it stopped and opens it; finished, paid steps are not repeated.',
  ),
  HelpTopic.actionRequest => const HelpText(
    'Start the request',
    'You asked for a change to this app, a feature or a fix. The button starts a run for '
        'it and opens that run; its spec still waits for your approval.',
  ),
  HelpTopic.actionRule => const HelpText(
    'Decide the rule',
    'One of your corrections suggested a rule. The button opens the Inbox, where you '
        'approve, edit or reject it.',
  ),
  HelpTopic.actionPitch => const HelpText(
    'Look at the pitch',
    'The app\'s pitch is ready: a short presentation of what it does and why. The button '
        'opens it.',
  ),
  HelpTopic.actionSetup => const HelpText(
    'Finish the setup',
    'Something App Factory needs on this computer is missing or failing. The button opens '
        'the setup checklist, which says what to do.',
  ),
  // Inbox, rulebook and the rule dialogs.
  HelpTopic.inbox => const HelpText(
    'Inbox',
    'Rules proposed from your corrections of a result. A rule counts only after you '
        'approve it: then reviews may cite it.',
  ),
  HelpTopic.ruleDecision => const HelpText(
    'Approve, Edit or Reject',
    'Approve makes the rule count from the next review on; it needs a scope. Edit lets '
        'you change the wording, scope and the rest, and approves it. Reject drops it, '
        'with your reason.',
  ),
  HelpTopic.ruleEdit => const HelpText(
    'Edit the rule',
    'Change what the rule says and when it applies, give it a scope, then Save and '
        'approve. Your reason for the change is kept in the rule\'s history.',
  ),
  HelpTopic.ruleScope => const HelpText(
    'Scope',
    'What part of an app the rule is about. Taste scopes: layout, wording, flows, '
        'defaults, visual style, components; house scopes: stack, known bugs. A rule '
        'needs one before you can approve it.',
  ),
  HelpTopic.ruleCheckedFrom => const HelpText(
    'Checked from',
    'What the review looks at to check the rule: the code, a screenshot, both, or '
        'nothing (it cannot be checked).',
    'Buttons say what they do: a screenshot.',
  ),
  HelpTopic.ruleReject => const HelpText(
    'Why',
    'Your reason is kept in the rule\'s history. A rejected or retired rule is never '
        'cited again.',
  ),
  HelpTopic.rulebook => const HelpText(
    'Rulebook',
    'Every rule: proposed, approved and retired. Only approved rules are used: a review '
        'finding must cite one. Click a heading to order the rules by it, again to reverse '
        'the order. Click a rule for all its fields and its history.',
  ),
  HelpTopic.rulebookScope => const HelpText(
    'Scope filter',
    'Shows only the rules of one scope, or those with no scope yet.',
  ),
  HelpTopic.rulebookStatus => const HelpText(
    'Status filter',
    'Shows only proposed, approved or retired rules. Proposed ones wait in the Inbox.',
  ),
  HelpTopic.ruleNearest => const HelpText(
    'Nearest rules',
    'Rules that say something close to this one. Look at them before you approve, so two '
        'rules do not say the same thing.',
  ),
  HelpTopic.ruleHistory => const HelpText(
    'History',
    'Every decision on this rule: when, by whom and why.',
  ),
  HelpTopic.ruleRetire => const HelpText(
    'Retire',
    'Takes an approved rule out of use, with your reason. Reviews no longer cite it; it '
        'stays in the rulebook as retired.',
  ),
  // Settings.
  HelpTopic.settingsApp => const HelpText(
    'This app',
    'Settings of this desktop app: the setup checklist, how much the screens show and '
        'desktop notifications. They are saved on this computer only.',
  ),
  HelpTopic.settingsConnection => const HelpText(
    'Connection to the engine',
    'Where this app finds the engine and the token it shows it. Change them when the '
        'engine runs at another address or its token changed, then press Connect.',
  ),
  HelpTopic.setupChecklistLink => const HelpText(
    'Setup checklist',
    'What App Factory needs on this computer, one row each, with what to do when one '
        'fails.',
  ),
  HelpTopic.viewLevel => const HelpText(
    'The full view',
    'Off: the screens show what you decide. On: also the mechanics, such as each run\'s '
        'Details, the passed checks, the mode and the model per stage.',
  ),
  HelpTopic.settingsMode => const HelpText(
    'Mode',
    'Live makes real model calls, which cost money. Scripted uses canned answers: no '
        'model, no cost. Set it with FACTORY_MODE in .env and restart the engine.',
  ),
  HelpTopic.modelServer => const HelpText(
    'Model server',
    'Where the model calls go: OpenRouter, Anthropic, OpenAI, or a server of your own '
        'that speaks the OpenAI API (Ollama, for example). The key stays in .env; it is '
        'never typed here.',
  ),
  HelpTopic.builderModel => const HelpText(
    'Builder model',
    'The model that writes the app\'s code. Type the model id as your server names it.',
  ),
  HelpTopic.lightModel => const HelpText(
    'Light model',
    'The model for the shorter jobs: shaping the spec, the review and learning rules. A '
        'cheaper model usually does.',
  ),
  HelpTopic.imageModel => const HelpText(
    'Image model',
    'The model that draws each phone app\'s icon, from what your model server offers. A '
        'choice is saved at once.',
  ),
  HelpTopic.testConnection => const HelpText(
    'Test the connection',
    'Sends one short model call ("Reply with OK.") with the saved settings and says '
        'whether the model answered and how fast. It needs live mode.',
  ),
  HelpTopic.stageModels => const HelpText(
    'Model per stage',
    'For each stage, cheap uses the light model, best the builder model, balanced what '
        'the stage uses by default. Save applies to runs started after.',
    'Review on best: a stronger model reviews the build, at a higher cost.',
  ),
  // The setup checklist.
  HelpTopic.setupChecklist => const HelpText(
    'Setup checklist',
    'What App Factory needs, one row each: passed, failed with what to do, or not needed. '
        'Fix a failed row and press Refresh. The outside builder and phone apps rows are '
        'optional.',
  ),
  HelpTopic.setupModel => const HelpText(
    'A model answers',
    'Passes when the last connection test got an answer from the model server. Check '
        'makes that test now: one short model call.',
  ),
  HelpTopic.setupIdeas => const HelpText(
    'The ideas repository',
    'Ideas from the phone come in through your ideas repository. This row passes when '
        'the engine\'s last check of it worked.',
  ),
  HelpTopic.setupToken => const HelpText(
    'The GitHub token',
    'The engine reads the ideas repository with the token in .env. It needs read access '
        'to that repository\'s contents, nothing more.',
  ),
  HelpTopic.setupBrowser => const HelpText(
    'The browser check',
    'Web apps are checked in a browser that App Factory starts by itself. This row passes '
        'when that browser opens a page.',
  ),
  HelpTopic.setupPhone => const HelpText(
    'The phone',
    'Passes once an idea from App Factory\'s phone app has arrived.',
  ),
  HelpTopic.setupOutside => const HelpText(
    'An outside builder',
    'Optional. Claude Code or OpenCode, installed on this computer, can build instead of '
        'the built-in builder. A phone app needs one.',
  ),
  HelpTopic.setupFlutter => const HelpText(
    'Phone apps',
    'Optional. Passes when this computer is set up to build Android apps with Flutter. '
        'Needed only for phone apps.',
  ),
  HelpTopic.setupRefresh => const HelpText(
    'Refresh',
    'Reads the checklist again. A failed browser or phone apps row is tested again in '
        'the background, so it may take a few seconds to change.',
  ),
  HelpTopic.productionLine => const HelpText(
    'Production line',
    'Every app whose latest run is building sits at the stage that run is in. A pause '
        'mark means the run waits for your answer. The tray after Deliver counts the '
        'delivered apps; a red tray under a stage counts the apps whose latest run stopped there.',
  ),
  HelpTopic.todos => const HelpText(
    'To-dos',
    'Everything that waits for you, in one list. The search on the left finds a to-do by its '
        'words. A to-do marked Request is a rule your corrections suggested: click it to read '
        'it and decide. The number on the rail counts them all.',
  ),
  HelpTopic.todoList => const HelpText(
    'To-dos',
    'A spec to answer, a result to approve, a stopped run to resume, a request from the '
        'phone, a pitch to look at or a setup step. Each button opens the page where you '
        'do it. A request (a proposed rule) opens in a window with Approve, Edit and Reject.',
  ),
  HelpTopic.requests => const HelpText(
    'Requests',
    'Rules proposed from your corrections of a result. A rule counts only after you '
        'approve it: then reviews may cite it.',
  ),
  // M48 H2: "Usage", as the section's heading.
  HelpTopic.dashboardLive => const HelpText(
    'Usage',
    'What your AI accounts have used and what is running on this computer, from the board '
        'script named in FACTORY_BOARD_SCRIPT. Each line says when that limit resets and how '
        'much of it is used; the bar turns amber from 70 % and red from 90 %, and the tick '
        'marks the reserve held back. The engine only shows it: nothing on the board changes a run.',
  ),
  HelpTopic.dashboardRunning => const HelpText(
    'Running',
    'The agents working on this computer now, from the same board as Usage: each with its '
        'project, branch and how long it has run; the dot is its vendor\'s colour. Point at '
        'one to see its last line of output. When they do not all fit, "+N more" opens the '
        'whole board.',
  ),
  HelpTopic.dashboardProcesses => const HelpText(
    'Processes',
    'A process is an agent working on this computer now, or a series runner that has not '
        'finished, read from the same board as Usage. While any run, each shows as a pill under '
        'the cards, and this heading goes. Nothing here starts or stops them.',
  ),
};

/// M26 P3: the (i) beside an action button explains that kind of action.
HelpTopic actionHelp(String kind) => switch (kind) {
  'spec' => HelpTopic.actionSpec,
  'result' => HelpTopic.actionResult,
  'resume' => HelpTopic.actionResume,
  'request' => HelpTopic.actionRequest,
  'rule' => HelpTopic.actionRule,
  'pitch' => HelpTopic.actionPitch,
  'setup' => HelpTopic.actionSetup,
  _ => HelpTopic.appsActions,
};
