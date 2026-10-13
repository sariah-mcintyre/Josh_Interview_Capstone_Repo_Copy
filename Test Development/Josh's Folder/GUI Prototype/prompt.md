# Description:
The project that this is for, is automating a fiber alignment system using camera vision and moving 5 axis, x,y,z on stages and then using tip and tilt to move the test object to center the laser onto the exact center of the test project. The idea is that the user will be able to press the align button and automate the alignment of the fiber optic to maximize reflected data.
I want it to look like the gui in GUI_visual.png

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
I will be referring to the GUI_visual.png for the following functions of the buttons in the GUI. I want to press A and D to move the X coordinate left (A) and right (D), to move the Y coordinate up and down I want to press the W key (up) and the S key (down), to move the Z coordinate positive and negative directions I want to press the E key (positive) and the Q key (negative), to move tip I want to press the C key (positive) and the Z key (negative), and to move tilt I want to press the R key (positive) and the F key (negative). Have an option to hold down the buttons when using manual move. The 9 buttons on the bottom left are for manually moving the test object in the camera view window, by the click of the mouse or by pressing the buttons on the keyboard. The coarse and fine buttons are for manual movement as well (selected by clicking the mouse). The big box with an x is camera view from a camera that will be plugged in via usb. The 5 boxes on the right for x,y,z,tip,tilt are for current position of the axes and for manual submission of the axes. This is done by clicking the desire box that the user wants to edit, inputting the desired coordinate number, the pressing enter to make the motors move the test subject to go to that position. If the user tries to input a position that is "out of scope" or will exceed the potential of the three stage motors and goniometers for rotation, then it will not allow them to move it and a pop up window will remind them and require them to press an ok button for the pop up window to close. The moving box is a light signifying to the user that the test object is moving (the motors have moved position) so that they know the camera feed isn't current and needs to be updated. The power box shows how strong of a signal we have coming back into the fiber optic after reflecting off the test subject. The align button automatically aligns the test subject into the position and rotation to maximize the reflected power back into the fiber optic for maximum data. The set as home button is to set the 5 positions to a "home" location and the home button is to go to that location. Step control is to manually put in how many units you want the stage or goniometer to move by (in microns or microdegress for example). The stop button functions almost as an Emergency stop to stop movement of the test subject in case the user thinks it will crash.
