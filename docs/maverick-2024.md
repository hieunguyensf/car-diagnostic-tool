# 2024 Ford Maverick hybrid

Hieu's truck is the 2.5L hybrid. That variant is the default profile (`config/vehicles/ford-maverick-2024.yaml`) and the default simulator class `ford_maverick_2024_hybrid`. The EcoBoost block in the same file is a secondary profile (`OBD2APP_VARIANT=ecoboost`).

## Values and sources

Owner's manual PDF (Ford, 202307), not stored in git:

https://www.fordservicecontent.com/Ford_Content/Catalog/owner_information/2024_Ford_Maverick_Owners_Manual_version_1_om_EN-US.pdf

| Item | Hybrid (default) | EcoBoost (secondary) |
|---|---|---|
| Engine | 2.5L, 2,490 cm³, 13.0:1 | 2.0L, 1,999 cm³, 10:1, turbo |
| Oil with filter | 5.7 qt (5.4 L), SAE 0W-20, WSS-M2C962-A1 | 5.5 qt (5.2 L), SAE 5W-30, WSS-M2C961-A1 |
| Fuel tank | 13.8 gal (52.2 L) | 16.5 gal (62.4 L) |
| Fuel | Regular unleaded, minimum 87 octane. Hybrid may use E15, not E85. | Same 87 octane note in the fuel chapter. |

Intelligent Oil-Life Monitor, same manual: the message can be up to one year or 10,000 mi (16,000 km), and a hybrid can pass 10,000 mi before the message. Change the oil within two weeks or 500 mi of the message, then reset the monitor. Never exceed one year or 10,000 mi. If the monitor fails, use six months or 5,000 mi. The app stores that 10,000 mi / 12 month cap and keeps the monitor note on the item. It does not invent a different hybrid mileage.

The printed manual does not include the mileage table. It points at https://www.ford.com/support/maintenance-schedule which asks for a VIN. Cabin filter, coolant, brake fluid, and tire rotation stay without a mileage until that schedule is copied in.

Tires, 2024 Maverick order guide (Ford Media, 02/01/24): XL and XLT P225/65R17, Lariat 225/60R18, Tremor 235/65R17. Trim is unknown, so the profile uses 225/65R17. Pressures stay on the door label.

https://www.fromtheroad.ford.com/content/dam/fordmediasite/us/en/library/2024/order-guides/2024_Ford_Maverick_Order_Guide.pdf

Atlas Blue Metallic (order code B3) is a 2024 color in that guide. Area 51 and Alto Blue were dropped for 2024. The hex `#1B4E8C` is an approximation for the generic drawing, not a Ford color chip.

The dashboard hero is an AI-generated front three-quarter render of a Maverick in Atlas Blue, chosen by Hieu for personal use in this app. It is not a Ford photograph and not a license to the marks visible in the render. The files are `web/public/vehicles/maverick/` (WebP and JPEG at 640, 960, and 1280). A profile with no `image` falls back to the generic SVG.

The owner's manual does not name the diagnostic bus. The simulator uses ISO 15765-4 CAN, 11-bit, 500 kbit/s (python-OBD protocol id 6), which is the usual US light-duty setting for this era. Only standard Mode 01 reads, plus Mode 03/07/09. No Ford-specific PIDs.

## Engine-off electric driving

The manual says that once warm, the gasoline engine normally stops while coasting slowly, stopping, or sitting still, and the instant-economy gauge is replaced by an electric-driving message. The hybrid simulator does that after coolant reaches about 70 °C and speed is under 30 km/h: RPM, MAF, and fuel rate are a real zero (`ok=true`), not a dropout and not the MAF-zero glitch. The dashboard replaces the RPM readout with "Engine off" and hides instant economy so it does not flash 0 mpg. Trip distance still counts. Trip mpg stays blank until some gasoline has been used.

`OBD2APP_SIM_START_S=300` starts the city loop already warm, which is the electric-drive window. The default start is 0, so a fresh session shows the gasoline engine running until it is warm.

## Your manual PDF

Save it under `var/manuals/` or anywhere outside the repo and add it from the Manual page. Do not commit it.

A local index of that PDF (downloaded to `/tmp`, then deleted from the work tree) finished `ready`: 558 pages, 555 with text. Search hits included "Intelligent Oil Life Monitor" (p. 313), the hybrid tank "13.8 gal (52.2 L)" (p. 380), SAE 0W-20 `WSS-M2C962-A1` (p. 376), the 10,000 mi / one year oil cap (p. 460), and the instant fuel economy gauge being replaced during electric operation (p. 123).
