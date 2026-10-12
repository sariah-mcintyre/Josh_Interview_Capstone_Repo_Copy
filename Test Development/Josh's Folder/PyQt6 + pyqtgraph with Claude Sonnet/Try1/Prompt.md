Hi, thank you for reading this file. Using the highest level reasoning I want you to design a skeleton code base as described below. Make the GUI slick, beautiful, functional, and readable.

This Design Tree is my vision for the software architecture. It designed so that the highest level file is the "executable" script which imports all other files listed as the direct branches and those imported files will import their direct branches and so on. Additional imports my otherwise be specified as needed. All json files will be imported into each relevant file. For installation, the highest level file will be saved to a storage location in the same folder as the "MicroPDV Resources" folder. Every other file will be saved inside that folder under the path: "MicroPDV resources/code" (mostly python files), "MicroPDV resources/Saved Data" (experiment results), "MicroPDV resources/Settings" (json files), or "MicroPDV resources/GUI Visuals". The architecture was designed to be modular, object-oriented, and flexible to new drives, new GUI control options (which can be activated or suppressed in settings) etc. I want the highest level scripts like the MicroPDV Auto Alignmnet.py to be clear and simple for project flow, GUI.py should also be relatively simple controlling highest level logics, and the other scripts carry the more technical aspects to the functionality of the program. For the abstract classes, I want the most relevant methods to be used so that future implementation for hardware specific can be simplified as much as possible. If you think it is necessary, we may even implement an abstract class for GUI control features (scroll wheels, buttons, etc) UNLESS you think that is overkill. The overarching MAIN GOALS for this architecture is object oriented, readability, and nothing redundant or hard coded. 

Design Tree:

	- MicroPDV Auto Alignment.py
		Main executable script. This file will "run" the program. It controls the highest level logic 
		
		- Driver_Class.py as dc
			Defines the abstract class used for class instantiation for interfacing unique hardware with GUI controls.
			
		- Drivers.py as d
			Defines each driver class for each specific hardware by inheriting the driver family class. Driver functions will control the hardware actuation and acquisition (motors, sensors, etc.).
			
		- GUI.py
			Defines functions relating to the user level GUI operation. This defines the interface between the user with the real time display, the controls which will send commands to the drivers, and the settings. This script defines what each screen looks like, the structure, how everything operates, and calls specific GUI features like "buttons" or "sliders" from GUI_utils.py (unless the function calls from the GUI library are super basic). 
			
			- GUI_utils.py as gu
				A collection of helper functions for the GUI such as visual features (sliders, buttons, etc.) or back end features (saving settings, processing a command, etc.). 
				
		- Testing.py as test
			A collection of sub tests. Tests should be created to be simple and run feedback through the command line instead of the GUI. Tests should be designed to test the functionality of isolated GUI features, driver features, or the integration of either. Consider skipping this script of leaving it blank for future use.
			
		- Power_Optimization.py as po
			Functions relative to the fiber power optimization. Will likely have to interface with third party software. 
			
		- Computer_Vision_Centering.py as cvc
			Functions relative to the computer vision and alignment algorithms. Will have to interface with a camera - those interface functions likely to be imported from drivers.
			
		- Experiment.py as e
			Optional. This would run the experiment once it is aligned. This might be out of scope for the project. So leave it blank for now. 

		- Settings.json
			Settings for the visual, process, and driver preferences.
			
Any repetitive functions or "in the weed" computations function can be added to new XXX_utils.py files.

I want start screen with logos, and compressed logos on main screen. 

I want placeholder functions with constant terminal feedback every time user inputs are given through the GUI that explains which placeholders are firing (eg. "Translating X by ## microns" "Tipping by ## microdegrees" "optimizing power" etc) this terminal feedback can be turned on and off. I want controls to highlight a certain color when the mouse hovers over them (for only scroll wheels?).

Right now we are just building the skeleton code for everything except the GUI. So I want basic place holder functions that print to the terminal for everything except the GUI which should be filled out and completely functional. 

Let me know if you need me to upload any logos or Icons I want in the GUI of if it's better to have another file or header in a file that defines the path to each necessary GUI visual. 

The Color Scheme.png defines the colors to use in the GUI.

The Control Screen.png and Logo Screen.png are what those screens should look like. Below are notes for how they behave:

Logo Screen is the first screen to come on. Check box for verbose terminal defaulted to checked.

Settings button brings up empty an empty screen that says "Settings set here".

Start button closes the logo screen and opens the Controls Screen.

This is the control screen.

Camera feed should be black right now and point to a place holder function that does nothing at the moment.

Explain Controls buttons brings up another screen that is empty except for the words "Explain controls here".

Settings buttons brings up the same empty settings screen from before.

Verbose Terminal is checked on or off (depending on what was selected on the logo screen, but this value can change). Controls the verbose logging terminal.

Center and Align buttons just call place holder functions at the moment and report to the logging terminal.

Sliders Highlight as mouse hovers over the slider. Adjusting the slider value simply reports to the logging terminal and updates the cur_pos for that axis. The Job buttons also change the cur_pos for that axis and report the change to the terminal. 
