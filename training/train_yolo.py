"""Fine-tuning d'un modele YOLO sur VehiDE converti.

Usage :
    python training/train_yolo.py --data data/vehide_yolo/vehide.yaml
    python training/train_yolo.py --data data/vehide_yolo/vehide.yaml --model yolov8s.pt --epochs 50

Le meilleur modele est ecrit dans runs/detect/<nom>/weights/best.pt ;
le copier ensuite vers models/damage_yolo.pt pour l'agent image.
"""

import argparse

SEED = 42
PATIENCE = 10


def main() -> None:
    parser = argparse.ArgumentParser(description="Fine-tuning YOLO sur VehiDE.")
    parser.add_argument("--data", default="data/vehide_yolo/vehide.yaml", help="fichier vehide.yaml")
    parser.add_argument("--model", default="yolov8n.pt", help="modele pre-entraine de depart")
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--name", default="vehide", help="nom du dossier d'experience dans runs/")
    args = parser.parse_args()

    # Import local : ultralytics n'est necessaire que pour l'entrainement
    from ultralytics import YOLO

    model = YOLO(args.model)
    model.train(
        data=args.data,
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        seed=SEED,
        deterministic=True,
        patience=PATIENCE,
        name=args.name,
    )

    # Validation du meilleur modele sur le split val
    metriques = model.val(data=args.data, imgsz=args.imgsz, batch=args.batch)
    boites = metriques.box
    vitesse = metriques.speed.get("inference", 0.0)
    print("Resultats de validation :")
    print(f"  mAP50     : {boites.map50:.3f}")
    print(f"  mAP50-95  : {boites.map:.3f}")
    print(f"  precision : {boites.mp:.3f}")
    print(f"  recall    : {boites.mr:.3f}")
    print(f"  inference : {vitesse:.1f} ms/image")
    print(f"Meilleur modele : {model.trainer.best}")


if __name__ == "__main__":
    main()
