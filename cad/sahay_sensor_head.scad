// SAHAY - Sensor Head Enclosure (Parametric Draft)
// Designed for NVIDIA Jetson Orin Nano Developer Kit (Carrier: ~100x79x29mm)
// Label: AI-GENERATED DRAFT - SUBJECT TO PHYSICAL HUMAN MEASUREMENT & VERIFICATION

$fn = 40;

// Internal Dimensions (Clearance for Orin Nano + Heatsink + Front I/O)
internal_w = 125.0; // Width (X)
internal_d = 110.0; // Depth (Y)
internal_h = 75.0;  // Height (Z)
wall = 2.5;         // Shell wall thickness

// External Dimensions
ext_w = internal_w + 2 * wall;
ext_d = internal_d + 2 * wall;
ext_h = internal_h + 2 * wall;

module enclosure_body() {
    difference() {
        // Outer rounded cube
        hull() {
            translate([2, 2, 0]) cylinder(r=2, h=ext_h);
            translate([ext_w-2, 2, 0]) cylinder(r=2, h=ext_h);
            translate([ext_w-2, ext_d-2, 0]) cylinder(r=2, h=ext_h);
            translate([2, ext_d-2, 0]) cylinder(r=2, h=ext_h);
        }
        
        // Inner cavity
        translate([wall, wall, wall])
            cube([internal_w, internal_d, internal_h + 5]);
            
        // Front Panel Apertures (at Y = 0)
        // 1. Camera Bezel Aperture (28mm dia centered at X = 65, Z = 45)
        translate([65, -1, 45])
            rotate([-90, 0, 0])
            cylinder(d=28, h=wall + 2);
            
        // 2. Dual Mic Ports (2.5mm dia at X = 35 and X = 95, Z = 55)
        translate([35, -1, 55])
            rotate([-90, 0, 0])
            cylinder(d=2.5, h=wall + 2);
            
        translate([95, -1, 55])
            rotate([-90, 0, 0])
            cylinder(d=2.5, h=wall + 2);
            
        // 3. Status LED Apertures (Amber & Green at X = 45 and X = 52, Z = 20)
        translate([45, -1, 20])
            rotate([-90, 0, 0])
            cylinder(d=3.2, h=wall + 2);
            
        translate([52, -1, 20])
            rotate([-90, 0, 0])
            cylinder(d=3.2, h=wall + 2);
            
        // 4. IR Emitter Aperture (5mm dia at X = 80, Z = 20)
        translate([80, -1, 20])
            rotate([-90, 0, 0])
            cylinder(d=5.2, h=wall + 2);
            
        // Thermal Ventilation (Top & Side Slots)
        // Active Fan Intake Grille on Top (Z = ext_h)
        for (i = [0:6]) {
            translate([35 + i * 8, 40, ext_h - wall - 1])
                cube([4, 45, wall + 2]);
        }
        
        // Exhaust Vents on Rear / Side
        for (j = [0:4]) {
            translate([-1, 30 + j * 10, 30])
                cube([wall + 2, 5, 25]);
        }
    }
    
    // Internal Mounting Bosses for Orin Nano Carrier (M3 Heat-set inserts)
    // Carrier mounting hole pitch nominally 87mm x 58mm
    translate([wall + 19, wall + 26, wall])
        mounting_boss();
    translate([wall + 19 + 87, wall + 26, wall])
        mounting_boss();
    translate([wall + 19, wall + 26 + 58, wall])
        mounting_boss();
    translate([wall + 19 + 87, wall + 26 + 58, wall])
        mounting_boss();
}

module mounting_boss() {
    difference() {
        cylinder(d=7, h=6);
        // Core hole for M3 heat-set insert (4.2mm dia)
        translate([0, 0, 1])
            cylinder(d=4.2, h=6);
    }
}

enclosure_body();
