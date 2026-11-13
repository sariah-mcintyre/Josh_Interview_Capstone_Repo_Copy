Use PyQt6, PyQtGraph, logging, and time, at least... maybe other libraries.

# This AI prompt as two purposes: 
1. Create a professional, seamless, optimized GUI based on this prompt and visually identical to "MicroPDV Auto Alignment.pdf". The files with the most complexity will be control_tab.py, log_tab.py, project_start.py, settings_tab.py, and app_utils.py. Details below.
2. Ensure a working skeleton code that can be filled in later. Every other file not specified above should be as simple as functionally possible while implementing every requirement specified in this prompt. There should be many place holder functions that will change as the project developes. 

# I will explain the details of this prompt in this order:
- the timing of the program (threading)
- the behavior of the program window
- the behavior of each tab
- the desired functions in each script
- the log folder
After explaining the details you will plan to code the entire program according to the purposes and deatils of this prompt. You will double check that each purpose was respected and each detail fulfilled and make edits as needed before this session is over. 

# Now, lets explain the details:

## the timing of the program (threading)

this program will run on the main thread. A second thread will be created to run a poll_motors function. A third thread will run the logging function. A fourth thread will run the optimization functions when they are called and the thread will close when they are complete (one script runs at a time).

Use as necessary:
- Lock / mutex	Allows one thread at a time into a protected section of code
- Queue	Transfers work or results between threads safely
- Event / condition variable	Lets a thread wait until work or a state change is available
- Queued Qt signals and slots	Delivers a request or result to an object in its own thread

## the behavior of the program window

The program have the same proportions as the "MicroPDV Auto Alignment.pdf" - meaning each button, input box, graph, camera display, status bar, text, picture, or any other picture will have the same proportional size and spacing as the PDF. The window begins in full screen mode, but can be shrunk to an adjustable sized window as well.  

The Window doesn't use the default minimize, maximize, exit buttons. It uses buttons created to look like the referenced PDF as depicted on the same line as the tabs. There is also a status bar on the bottom as depicted in the PDF. 

If the exit button is selected and begin was never pressed, then it will close the program. If begin was pressed, then a dialog box asking to confirm save and exit and if exit is chosen, then the log is saved and the program closes, there is a exit without saving button too, and a cancel button. ESC is the same as pressing the exit button.

Dialog boxes may pop up on top.

Tabs can be swtiched to by clicking on them after the begin button is selected. Ctrl+tab and Ctrl+shift+tab can also navigate between live tabs.

The only colors used are:
#A3082A, #8C3A00, #10A170, #006073, #1FB3D1, #BDD6E6, #FFFFFF, #C7C9C7, #000000, #012C52 (this last color is only used for the background, outline of the live tab, outlines of all boxes and buttons)

The logos and pictures are located in the GUI visuals folder.

## the behavior of each tab

### Project Start
Shows a history of tests (Project, Date, Time, Final Postion and Orientation). Each selection is separated by a space for clarity. Scroll wheel IF necessary. Not shown on the PDF, but there should be a drop down to select the month (thats the how the log folders are organized).

Project: ... You can click this box and type in the name of the project you are working on. 

Notes: ... you can click this box and type notes.

Once you press the begin button your live tab will become the control tab and only after then can any of the tabs can be selected (except settings, that can always be selected). If you ever navigate back to the Project Start tab, the green button will then say "Continue"

### Control
pages 2, 3, and 4 of the PDF are the ready, moving, and error states. Greyed out buttons and boxes cannot be interacted with in those states. 

Any button can be selected by the mouse, but the keyboard is meant to control the buttons primarily (either a key or combination of keys). Note the spacing of the buttons is intentional including the spacing of the letters or words or arrow pictures (which pictures are partially behind certain buttons).

Placement of the XYZ axis is super critical too. Spacing and size of each feature should be proportional (x/y) to screen size. 

The big white box is the camera display feed.

The letters jog the motors. Press for one interval, or press and hold for continuous. You can also hover the mouse over any button and scroll (scroll up will always be a positive jog for the relevant axis even if the button is a negative button). If a value typed, scroll, or key press attempts to go over +/- 4mm or +/- 10 Deg, the function never sends the command to the motors, a dialog box pops up with a warning, and the relevant axis remains unchanged. Motor calls are logged.

Jog intervals are increase by hovering the mouse and scrolling on either box, clicking the box and typing a value, or pressing the -,+ or [,] keys. Note the PDF is wrong, the second jog interval should be in units of uDeg. 

Notes, click and type. Saved on program close.

Save and Run Test pops up a dialog confirmation, then cancels or saves log and closes program. 

Center calls the computer_vision_centering.py function which is noted in the log, and for now just waits 3 seconds (place holder function) in the moving state.

Optimize Power calls the optimize_power.py function which is noted in the log, and for now just waits 3 seconds (place holder function) in the moving state.

Set home DOES NOT MOVE any motors, BUT it does set the POS and Orientation display values to zero. NOTE: These display values are not the actual values and the limits that pop up the warning diaolog box are governed by the actual values.

Home moves the motors back to the most resent Home or zero position

The Box displaying the pos and orientation values can be edited by clicking and typing, or hovering and scrolling (over one value at a time).

Graph shows the current display values in real time. Use PyQtGraph. Make it look good.

### Log
Shows a history of tests (Project, Date, Time, Final Postion and Orientation). Each selection is separated by a space for clarity. Scroll wheel IF necessary. Not shown on the PDF, but there should be a drop down to select the month (thats the how the log folders are organized).

There should be a scroll bar on the Log display dialog box if necessary too. It updates live if current log is selected. The title with the "Project: ..." should never be hidden.

### Settings
Settings is full of settings. I did not populate this part. Please on choose settings that are obvious and necessary. We can always add these later. They may be toggle switches, drop down menus, or input boxes. We can do a lot of these later. 

Note that settings are stored in the settings.json file. And that multiple .jsons can be written so different settings configurations can be loaded and saved (an example setting to use)

## the desired functions in each script

THESE ARE ALL BASIC SCRIPTS COMMENT CLEARLY AND OBVIOUSLY THE PLACE HOLDER FUNCTIONS. MAKE SURE THAT EVEN THOUGH THEY ARE PLACE HOLDERS THEY ARE ATTACHED TO THREADS IF SPECIFICALLY REQUIRED BY THE PROMPT, THAT THE LOG IF REQUIRED BY THE PROMPT, THAT THEY INTERFACE WITH VARIABLES AS NECESSARY FOR THE PROMPT.

- computer_vision_centering.py - place holder, calls the camera driver
- power_optimization.py - place holder, calls software_interafce.py function
- driver_class.py - abstract class. BASIC SETUP: motor params are motorNum, (maybe) distance. Methods are connect, disconnect, move, poll_position. Figure out what is appropriate for the camera driver
- drivers.py - motor and camera drivers - place holdler
- software_interface.py - have a the optimize_power.py function call this place holder function
- app_controller.py - basic app controller, top level logic 
- app_utils.py - handles logging, and saving, and anything else needed
- dependencies_manager.py - first this to run inside the MicroPDV Auto Alignment.py script. It ensures that the libraries need 


## the log folder
logs should have meta data: Project name, date, time, and notes

the title of each log should be the Project name, and an abbreviated date/time format

when a log is saved on program close, it should be put in a folder corelated to the month and year (eg. June 2025 or September 2026)

logs should record timestamps of current position and orientation. Formated briefly but clearly/readable. at 4 SPS (example of a setting to use). In between those lines should also be recorded ACCURATE time stamps for the moment any command was made to the motors, Home, Set Home, Center, Optimize Power, or Save and Run Test is selected. 