# Lidköping, fri värld

En open world-simulator av Lidköping i webbläsaren (WebGL 2). Gå, kör bil och flyg över staden, Lidan och Vänern. Datum och klockslag styr solen, månen, årstiden, snön, isen, löven och åkrarna.

## Starta

Allt i `public/` är en statisk webbplats utan byggsteg:

```sh
cd public && python3 -m http.server 8000
```

Öppna sedan http://localhost:8000 i en webbläsare med hårdvaruacceleration.

## Styrning

| | Gå | Bil | Flyg |
|---|---|---|---|
| W / S | fram, bak | gas, broms | mer, mindre gas |
| A / D | sidled | styr | roder |
| Pilar | gå | kör | ↓ nos upp, ↑ nos ner, ←/→ rolla |
| Mellanslag | hoppa | handbroms | broms på marken |

`1` `2` `3` byter färdsätt, `E` kliver i eller ur (även parkerade bilar), `C` byter kamera, `R` ställer tillbaka bilen eller planet, `T` öppnar panelen, `M` ljud, `H` döljer instrumenten. På mobil finns styrspak och pedaler.

## Modellerna

`public/models/` innehåller hela staden som Wavefront `.obj`, och filerna kan öppnas i till exempel Blender. Enheten är meter, Y är upp och origo ligger på Nya stadens torg.

- `tile_XX_YY.obj`: 92 kartrutor på 1 × 1 km med terräng, vägar, vägmarkeringar, räls, broar, kajer och ett objekt per hus (`hus_…`)
- `omland.obj`: Kinnekulle och Kålland i låg upplösning
- `bil.obj`, `flygplan.obj`, träd, lyktstolpar och kraftledningsstolpar
- `lidkoping.mtl`, `fordon.mtl`: material

## Bygga om världen

```sh
pip install numpy scipy pillow shapely mapbox_earcut pyarrow
python tools/fetch_data.py data-cache
python tools/build_world.py data-cache public
python tools/build_models.py public
```

## Vad som är verkligt och vad som är uppskattat

Husens läge och form, vägar, vatten, skog, parker och terräng kommer från öppna kartdata. Källorna saknar nästan helt hushöjder, takformer och färger, så de är uppskattade efter hustyp, yta och läge. Rådhuset och kyrktornen är förenklade tolkningar, inte uppmätta. Träden i skog och trädgårdar är utslumpade inom rätt områden. Vädret under "Efter datum" är simulerat efter årstidens normala mönster, inte hämtat från SMHI.

## Källor och licenser

- Kartdata © OpenStreetMaps bidragsgivare, Overture Maps Foundation och Microsoft ML Buildings, [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Det gäller även de härledda filerna i `public/models` och `public/data`.
- Höjddata: [Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) (Mapzen, AWS Open Data)
- [three.js](https://threejs.org), MIT (`public/vendor/THREE-LICENSE`)
- Texturer, fordon och träd är skapade för projektet av skripten i `tools/`

## Hela staden som en fil (.glb och .blend)

    pip install numpy scipy pillow bpy
    python tools/export_city.py public ut

Skriver `ut/lidkoping.glb` och `ut/lidkoping.blend` (cirka 100 respektive 80 MB, därför inte incheckade).
Båda visar sommar i dagsljus med inbäddade texturer; väder, årstider och nattljus finns bara i webbversionen.
I `.blend` är varje hus ett eget objekt och träd, bilar och lyktstolpar är instanser. I `.glb` är allt
sammanslaget per stadsdel och material, bilarna förenklade och skogen utglesad så att den går att visa i realtid.
Kartdata: © OpenStreetMap contributors, Overture Maps Foundation, Microsoft (ODbL).
