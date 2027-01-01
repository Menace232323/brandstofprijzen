# Brandstofprijzen

Dagelijks opgehaalde brandstofprijzen van een paar vaste tankstations rond Utrecht.

- `stations.json`: de stations en hun bron-URL's
- `fetch_prijzen.py`: haalt de prijzen op en schrijft `data/prijzen.json`
- `data/prijzen.json`: de laatste stand (de geschiedenis staat in de git-commits)

## Bronnen en voorrang

1. **iesberts**: het prijzen-endpoint van iesberts.com (alleen voor Iesberts)
2. **tankmaat**: stationspagina op tankmaat.nl
3. ~~tankslim~~: uitgeschakeld, tankslim.app weigert verzoeken vanaf servers (403)

Alleen Euro 95 wordt opgeslagen (`FUELS` in het script). Per brandstof wordt de prijs gekozen van de bron met de hoogste voorrang die een waarde heeft.

## Velden per brandstof

| veld | betekenis |
|---|---|
| `prijs` | gekozen prijs in euro per liter |
| `bron` | welke bron de prijs leverde |
| `gewijzigd_bron` | wanneer de bron zegt dat de prijs gewijzigd is (iesberts: moment van opslaan van de prijslijst) |
| `prijs_sinds` | sinds wanneer deze prijs ongewijzigd in dit bestand staat |
| `alle_bronnen` | de prijs per bron, ter vergelijking |

`tankslim_ververst_op` is het moment waarop Tankslim al zijn prijzen voor het laatst heeft ververst. Dat tijdstip geldt voor alle stations tegelijk.

## Handmatig draaien

```
python3 fetch_prijzen.py            # schrijft data/prijzen.json
python3 fetch_prijzen.py --dry-run  # alleen tonen
```

Voor privégebruik. Eén keer per dag, met een korte pauze tussen de verzoeken.
