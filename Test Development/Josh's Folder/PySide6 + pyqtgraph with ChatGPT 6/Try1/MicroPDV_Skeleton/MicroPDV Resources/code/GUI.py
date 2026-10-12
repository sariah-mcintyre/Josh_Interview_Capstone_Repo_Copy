"""MicroPDV GUI built from reusable Qt widgets; hardware actions remain placeholders."""
import logging
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QDialog, QLabel, QPushButton, QCheckBox,
    QSlider, QVBoxLayout, QHBoxLayout, QGridLayout, QFrame, QStackedWidget,
    QSizePolicy, QDialogButtonBox, QGroupBox
)
from logging_setup import configure_logging

log = logging.getLogger(__name__)
NAVY="#002E5D"; ROYAL="#0047BA"; WHITE="#FFFFFF"
DARK_GRAY="#141414"; MEDIUM_GRAY="#666666"
INFO="#006073"; SUCCESS="#006141"; WARNING="#8C3A00"; ERROR="#A3082A"
LIGHT_BLUE="#BDD6E6"; BLUE="#0072CE"; ORANGE="#D14124"; PLUM="#A73A64"; GREEN="#00966C"

APP_STYLE=f"""
QWidget {{ background: {WHITE}; color: {DARK_GRAY}; font-size: 10pt; }}
QMainWindow {{ background: {WHITE}; }}
QLabel#heading {{ color: {NAVY}; font-size: 18pt; font-weight: 700; }}
QPushButton {{ background: {NAVY}; color: {WHITE}; border: 1px solid {NAVY}; padding: 8px 12px; min-height: 24px; }}
QPushButton:hover {{ background: {ROYAL}; }}
QPushButton:pressed {{ background: {INFO}; }}
QCheckBox {{ spacing: 8px; }}
QSlider::groove:horizontal {{ height: 8px; background: {LIGHT_BLUE}; border-radius: 4px; }}
QSlider::handle:horizontal {{ background: {NAVY}; border: 2px solid {WHITE}; width: 20px; height: 20px; margin: -7px 0; border-radius: 11px; }}
QSlider::handle:horizontal:hover {{ background: {ROYAL}; border: 2px solid {ROYAL}; }}
QLabel#position {{ border: 1px solid #AAAAAA; padding: 3px; min-width: 62px; }}
QFrame#cameraFrame {{ background: #000000; border: 1px solid {NAVY}; }}
QLabel#cameraText {{ color: #777777; background: #000000; }}
QGroupBox {{ border: 1px solid {LIGHT_BLUE}; margin-top: 8px; padding-top: 8px; color: {NAVY}; font-weight: 600; }}
"""

class PlaceholderDialog(QDialog):
    def __init__(self, title, message, parent=None):
        super().__init__(parent); self.setWindowTitle(title); self.setMinimumSize(420,220)
        layout=QVBoxLayout(self); label=QLabel(message); label.setAlignment(Qt.AlignCenter); layout.addWidget(label)

class SettingsDialog(QDialog):
    def __init__(self, settings, parent=None):
        super().__init__(parent); self.settings=settings; self.setWindowTitle('Settings'); self.setMinimumSize(460,300)
        layout=QVBoxLayout(self); title=QLabel('Settings set here'); title.setObjectName('heading'); layout.addWidget(title)
        self.hover=QCheckBox('Highlight sliders on hover'); self.hover.setChecked(settings.get('gui','highlight_on_hover',default=True)); layout.addWidget(self.hover)
        self.axes=QCheckBox('Show axis controls'); self.axes.setChecked(settings.get('gui','show_axis_controls',default=True)); layout.addWidget(self.axes)
        self.camera=QCheckBox('Show camera feed'); self.camera.setChecked(settings.get('gui','show_camera_feed',default=True)); layout.addWidget(self.camera)
        self.verbose=QCheckBox('Verbose terminal feedback'); self.verbose.setChecked(settings.get('logging','terminal_feedback',default=True)); layout.addWidget(self.verbose)
        layout.addStretch(1); buttons=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel); buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject); layout.addWidget(buttons)
    def save_settings(self):
        self.settings.set('gui','highlight_on_hover',self.hover.isChecked()); self.settings.set('gui','show_axis_controls',self.axes.isChecked()); self.settings.set('gui','show_camera_feed',self.camera.isChecked()); self.settings.set('logging','terminal_feedback',self.verbose.isChecked()); self.settings.save()

class StartWindow(QMainWindow):
    def __init__(self, controller, settings, resources_dir):
        super().__init__(); self.controller=controller; self.settings=settings; self.resources_dir=Path(resources_dir); self.main_window=None
        self.setWindowTitle('MicroPDV Auto Alignment'); self.resize(1000,560)
        central=QWidget(); self.setCentralWidget(central); layout=QVBoxLayout(central); layout.setContentsMargins(24,24,24,24); layout.setSpacing(20)
        logos=QVBoxLayout(); logos.setSpacing(18)
        self.lanl_logo=QLabel('Los Alamos National Laboratory'); self.lanl_logo.setAlignment(Qt.AlignCenter); self.lanl_logo.setStyleSheet(f'color:{NAVY};font-size:25pt;font-weight:700;')
        logo_path=self.resources_dir/'GUI Visuals'/'logos'/'lanl_ultramarine.png'
        if logo_path.exists():
            pix=QPixmap(str(logo_path)); self.lanl_logo.setPixmap(pix.scaledToHeight(105,Qt.SmoothTransformation)); self.lanl_logo.setStyleSheet('background: transparent;')
        self.byu_logo=QLabel('BYU Capstone Logo'); self.byu_logo.setAlignment(Qt.AlignCenter); self.byu_logo.setStyleSheet(f'color:{NAVY};font-size:23pt;font-weight:700;')
        logos.addStretch(1); logos.addWidget(self.lanl_logo); logos.addSpacing(20); logos.addWidget(self.byu_logo); logos.addStretch(1); layout.addLayout(logos,1)
        controls=QHBoxLayout(); self.settings_button=QPushButton('Settings'); self.start_button=QPushButton('Start'); self.start_button.setMinimumWidth(230); self.start_button.setMinimumHeight(58); self.verbose=QCheckBox('Verbose Terminal'); self.verbose.setChecked(settings.get('logging','terminal_feedback',default=True))
        self.settings_button.clicked.connect(self.open_settings); self.start_button.clicked.connect(self.open_main)
        controls.addWidget(self.settings_button); controls.addStretch(1); controls.addWidget(self.start_button); controls.addStretch(1); controls.addWidget(self.verbose); layout.addLayout(controls)
    def open_settings(self):
        dialog=SettingsDialog(self.settings,self)
        if dialog.exec()==QDialog.Accepted:
            dialog.save_settings(); self.verbose.setChecked(self.settings.get('logging','terminal_feedback',default=True)); configure_logging(self.settings)
    def open_main(self):
        self.settings.set('logging','terminal_feedback',self.verbose.isChecked()); self.settings.save(); configure_logging(self.settings)
        self.main_window=MainWindow(self.controller,self.settings,self.resources_dir); self.main_window.show(); self.close()

class MainWindow(QMainWindow):
    AXES=(('X','microns','translate'),('Y','microns','translate'),('Z','microns','translate'),('Tip','microdegrees','tip'),('Tilt','microdegrees','tip'))
    def __init__(self, controller, settings, resources_dir):
        super().__init__(); self.controller=controller; self.settings=settings; self.resources_dir=Path(resources_dir); self.cur_pos={axis:0 for axis,_,_ in self.AXES}; self.axis_widgets={}
        self.setWindowTitle('MicroPDV Auto Alignment — Controls'); self.resize(settings.get('gui','window_width',default=1280),settings.get('gui','window_height',default=760))
        central=QWidget(); self.setCentralWidget(central); root=QVBoxLayout(central); root.setContentsMargins(20,16,20,16)
        top=QHBoxLayout(); top.addWidget(self._compact_logo('Los Alamos National Laboratory')); top.addStretch(1); top.addWidget(self._compact_logo('BYU Capstone')); root.addLayout(top)
        body=QHBoxLayout(); root.addLayout(body,1)
        self.axes_panel=QWidget(); axes_layout=QVBoxLayout(self.axes_panel); axes_layout.setContentsMargins(0,8,12,8); axes_layout.setSpacing(13)
        for axis,unit,kind in self.AXES: axes_layout.addWidget(self._make_axis_row(axis,unit,kind))
        axes_layout.addStretch(1); body.addWidget(self.axes_panel,6)
        self.camera_frame=QFrame(); self.camera_frame.setObjectName('cameraFrame'); self.camera_frame.setMinimumSize(300,220); self.camera_frame.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding); cam_layout=QVBoxLayout(self.camera_frame); self.camera_label=QLabel(''); self.camera_label.setObjectName('cameraText'); self.camera_label.setAlignment(Qt.AlignCenter); cam_layout.addWidget(self.camera_label); body.addWidget(self.camera_frame,5)
        bottom=QHBoxLayout(); self.center_button=QPushButton('CENTER'); self.align_button=QPushButton('ALIGN'); self.center_button.setMinimumHeight(72); self.align_button.setMinimumHeight(72); self.center_button.setStyleSheet(f'font-size:22pt;background:{NAVY};'); self.align_button.setStyleSheet(f'font-size:22pt;background:{NAVY};')
        self.explain_button=QPushButton('Explain Controls'); self.settings_button=QPushButton('Settings'); self.verbose=QCheckBox('Verbose Terminal'); self.verbose.setChecked(settings.get('logging','terminal_feedback',default=True))
        self.center_button.clicked.connect(self.center); self.align_button.clicked.connect(self.align); self.explain_button.clicked.connect(self.explain); self.settings_button.clicked.connect(self.open_settings); self.verbose.toggled.connect(self.set_verbose)
        bottom.addWidget(self.center_button,2); bottom.addWidget(self.align_button,2); side=QVBoxLayout(); side.addWidget(self.explain_button); side.addWidget(self.settings_button); bottom.addLayout(side,1); bottom.addStretch(1); bottom.addWidget(self.verbose); root.addLayout(bottom)
        self.apply_preferences()
    def _compact_logo(self,text):
        label=QLabel(text); label.setAlignment(Qt.AlignCenter); label.setStyleSheet(f'color:{NAVY};font-size:10pt;font-weight:700;padding:5px;border:1px solid {LIGHT_BLUE};'); return label
    def _make_axis_row(self,axis,unit,kind):
        row=QWidget(); grid=QGridLayout(row); grid.setContentsMargins(0,0,0,0); grid.setHorizontalSpacing(7); grid.setVerticalSpacing(2)
        slider=QSlider(Qt.Horizontal); slider.setObjectName(f'{axis.lower()}Slider'); span=self.settings.get('controls','translation_range_microns',default=1000) if kind=='translate' else self.settings.get('controls','rotation_range_microdegrees',default=1000); slider.setRange(-span,span); slider.setValue(0); slider.setTracking(True)
        name=QLabel(axis); name.setAlignment(Qt.AlignCenter); pos=QLabel('0'); pos.setObjectName('position'); pos.setAlignment(Qt.AlignCenter); pos.setToolTip(unit)
        buttons=[]
        for label,mult in [('⏪',-10),('◀',-1),('▶',1),('⏩',10)]:
            b=QPushButton(label); b.setFixedWidth(38); b.setToolTip(f'Jog {axis} {mult:+g} step(s)'); b.clicked.connect(lambda checked=False,a=axis,m=mult,k=kind,u=unit:self.jog(a,m,k,u)); buttons.append(b)
        slider.valueChanged.connect(lambda value,a=axis,k=kind,u=unit:self.slider_changed(a,value,k,u))
        grid.addWidget(slider,0,0,1,2); grid.addWidget(name,0,2); grid.addWidget(pos,1,2); 
        for i,b in enumerate(buttons): grid.addWidget(b,0,i+3)
        self.axis_widgets[axis]={'slider':slider,'position':pos,'buttons':buttons,'unit':unit,'kind':kind}
        return row
    def _log(self,message): log.info(message)
    def _update_position(self,axis,value):
        self.cur_pos[axis]=value; self.axis_widgets[axis]['position'].setText(f'{value:g}')
    def slider_changed(self,axis,value,kind,unit):
        self._update_position(axis,value); self._log(f'{axis} position set to {value:g} {unit} (placeholder; no hardware movement)')
    def jog(self,axis,multiplier,kind,unit):
        step=self.settings.get('controls','jog_small',default=1.0)*(10 if abs(multiplier)==10 else 1)* (1 if multiplier>0 else -1)
        slider=self.axis_widgets[axis]['slider']; new_value=max(slider.minimum(),min(slider.maximum(),slider.value()+step)); slider.setValue(round(new_value)); self._update_position(axis,slider.value()); self._log(f'Jogging {axis} by {step:g} {unit}; new cur_pos={self.cur_pos[axis]:g} (placeholder; no hardware movement)')
    def center(self): self._log('CENTER requested: running camera-centering placeholder'); self.controller.center_camera()
    def align(self): self._log('ALIGN requested: running power-optimization/alignment placeholder'); self.controller.optimize_power()
    def explain(self): PlaceholderDialog('Explain Controls','Explain controls here',self).exec()
    def open_settings(self):
        dialog=SettingsDialog(self.settings,self)
        if dialog.exec()==QDialog.Accepted:
            dialog.save_settings(); configure_logging(self.settings); self.apply_preferences(); self._log('Settings saved')
    def set_verbose(self,checked):
        self.settings.set('logging','terminal_feedback',checked); self.settings.save(); configure_logging(self.settings)
    def apply_preferences(self):
        self.axes_panel.setVisible(self.settings.get('gui','show_axis_controls',default=True)); self.camera_frame.setVisible(self.settings.get('gui','show_camera_feed',default=True))
        if self.settings.get('gui','highlight_on_hover',default=True):
            for item in self.axis_widgets.values(): item['slider'].setStyleSheet(f'QSlider::handle:horizontal:hover {{ background:{ROYAL}; border:2px solid {ROYAL}; }}')
        else:
            for item in self.axis_widgets.values(): item['slider'].setStyleSheet('')

def run_gui(controller,settings,resources_dir):
    app=QApplication.instance() or QApplication([]); app.setStyle('Fusion'); app.setStyleSheet(APP_STYLE)
    window=StartWindow(controller,settings,resources_dir); window.show(); return app.exec()
