# Description:
start here

# Design Tree:

	- MicroPDV Auto Alignment.py
		Main executable script. This file will "run" the program. It controls the highest level logic 
		
		- driver_class.py as dc
			Defines the abstract class used for class instantiation for interfacing unique hardware with GUI controls.
			
		- drivers.py as d
			Defines each driver class for each specific hardware by inheriting the driver family class. Driver functions will control the hardware actuation and acquisition (motors, sensors, etc.). Basic methods (which probably apply to most hardware drivers) can include: connect, disconnect, poll_position, move. 
			
		- app_controller.py as ac
			 It coordinates GUI requests, drivers, optimization, and vision without putting all that logic in GUI.py.
			
		- GUI.py
			Defines functions relating to the user level GUI operation. This defines the interface between the user with the real time display, the controls which will send commands to the drivers, and the settings. This script defines what each screen looks like, the structure, how everything operates, and calls specific GUI features like "buttons" or "sliders" from GUI_utils.py (unless the function calls from the GUI library are super basic). 
			
			- GUI_utils.py as gu
				A collection of helper functions for the GUI such as visual features (sliders, buttons, etc.) or back end features (saving settings, processing a command, etc.). 
				
		- testing.py as test
			A collection of sub tests. Tests should be created to be simple and run feedback through the command line instead of the GUI. Tests should be designed to test the functionality of isolated GUI features, driver features, or the integration of either. Consider skipping this script of leaving it blank for future use.
			
		- power_optimization.py as po
			Functions relative to the fiber power optimization. Will likely have to interface with third party software. 
			
		- computer_vision_centering.py as cvc
			Functions relative to the computer vision and alignment algorithms. Will have to interface with a camera - those interface functions likely to be imported from drivers.
			
		- experiment.py as e
			Optional. This would run the experiment once it is aligned. This might be out of scope for the project. So leave it blank for now. 

		- settings.json
Settings for the visual, process, and driver preferences. Also defines the path to each necessary GUI visual (eg. BYU Capstone logo, LANL logo, and the colors to be used in each aspect of the GUI). 

# BEHAVIOR:

[these files in the this dir] are the screens we will use. The button...
