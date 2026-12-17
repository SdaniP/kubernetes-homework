7.3. Fault tolerance explanations (MEPG2W)

1. Mi a Deployment szerepe?
Deklaratívan kezeli az alkalmazás kívánt állapotát (image, replikaszám, környezeti változók, erőforrások), vezérli a gördülő frissítéseket (rolling update) és a visszagörgetést (rollback), valamint ReplicaSeteken keresztül tartja fenn a kívánt Pod-példányokat.

2. Mi a ReplicaSet szerepe?
Folyamatosan ellenőrzi a selector alapján hozzá tartozó futó Podok számát, és garantálja, hogy mindig pontosan a kívánt mennyiségű Pod fusson a klaszteren.

3. Mi a Service szerepe?
Állandó belső virtuális IP-címet és DNS-nevet (NodePort esetén külső portot is) biztosít a változó Pod IP-címek fölött, és csak az egészséges (Ready) Podokra továbbítja a hálózati forgalmat.

4. Miért nem teszi tönkre tartósan az alkalmazást egy Pod törlése?
A Podokat a ReplicaSet felügyeli: törléskor azonnal észleli a hiányzó példányt, és létrehoz helyette egy újat, miközben a Service a futó egészséges Podok felé irányítja a forgalmat.

5. Mi történik a HPA replikaszámával egy Python Pod törlésekor?
A HPA a Deployment kívánt replikaszámát szabályozza, így egy Pod törlése nem csökkenti a HPA által megadott értéket. A ReplicaSet azonnal pótolja a kiesett Podot, a HPA pedig továbbra is az aktív Podok CPU-terhelése alapján tartja vagy módosítja a példányszámot.
