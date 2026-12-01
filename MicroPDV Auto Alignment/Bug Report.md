Bugs:
- Save Log and Exit pops up twice, and each log gets saved twice [FIXED]
- The status bar at the bottom doesn't show the whole project name [FIXED]
- Ctrl+shift+tab doesn't navigate the other way on tabs [FIXED]

- Job windows need to adjust when sigfigs are large [FIXED] [To my understanding this is fixed... I just made it so that the position coordinates go to a smaller font when large numbers are present]✅
- Settings.json saves active settings. So defaults are never securely stored [FIXED]
- Toggles sliders in the settings window need to be clicked in a small area in order to switch on/off. (ie. the "Start in full screen" option) [FIXED]
- GUI lags, badly once a third graph is added [FIXED] [The graphs were the cause, not the freeze: drawing them took over half of the GUI thread even with two graphs. Redrawn more efficiently: with all three graphs the GUI thread is now ~25% busy (was 55% with two graphs), ~17% with the power graph only, ~4% while frozen]
- Set as home button just moves the stages to 0,0,0,0,0 and doesn't sett the new position to zero. [FIXED]

Functional Suggestions:
- ⚠️LANL requested: we need to add a third graph for history of PDV power measurements. This will require some more delicate styling. Add a toggle option in the setting tab to display all three graphs or only the power graph. [FIXED] [Logos shrunk to a strip above the graphs; power graph on top, then position and orientation. Settings > Graph > "Show position / orientation graphs": off = the power graph alone fills the panel]
- Pause on the graph?? (freezes motors? and repol on resume?) and sliders on graph? Implement a pause button essentially. [FIXED] [except sliders] [Freeze (Ctrl P) button just below the jog intervals: stops the motors where they are, blocks every motor command and pauses the graphs. Sampling continues while frozen, so Resume shows live data at once]
- Press multiple buttons at one time to move multiple axis. (and don't grey everything out, just highlight used buttons) [FIXED]
- Add an operator to the start screen, meta data, and history display, [FIXED] [Operator box under the Project box; "Operator:" line in the log header; shown in History rows and the Log tab title]
- Possibly export files to their system. Circle back to this.
- Log file names should be with ProjectName_Operator_date.log [FIXED] [ProjectName_Operator_MM-DD-YY_HHMM.log - the time is kept so two tests on the same day get different names]

Visual Suggestions:
- Top bar could be smaller
- Font needs adjusting (more professional, smaller in most cases, less bold font)

- Font needs adjusting (smaller in most cases, less bold font) [FIXED]
- It would be nice if the line immediately under the live tab was removed [FIXED?]
- Box lines are slightly off on the start page (probably due to canva error)
- Check scroll bar is the correct color (origional prompt.md doesn't specify that color was off. Use the dark navy #012C52)
- Attempt to use traditional minimize/maximize/X tab
- Add the y-value positions on the right side of the graphs for convenience [FIXED]
- Add toggle option to remove the keys on the graph (they get in the way of the lines on the graph at the beggining) [FIXED] [Settings > Graph > "Show graph keys"]