import json

class ClinicalEvaluator:
    """
    Evaluation suite for measuring clinical extraction accuracy.
    Calculates Precision, Recall, and F1 for medical entities.
    """
    
    def calculate_metrics(self, ground_truth, predictions):
        """
        Compares expected vs actual extractions.
        ground_truth: list of dicts [{"test_name": "...", "value": "..."}, ...]
        predictions: list of dicts [{"test_name": "...", "value": "..."}, ...]
        """
        tp = 0 # True Positives
        fp = 0 # False Positives
        fn = 0 # False Negatives
        
        # Simple exact match for test_name and value
        matched_preds = [False] * len(predictions)
        matched_gt = [False] * len(ground_truth)
        
        for i, gt in enumerate(ground_truth):
            for j, pred in enumerate(predictions):
                if matched_preds[j]: continue
                
                # Loose matching for test names (case insensitive, partial)
                name_match = gt["test_name"].lower() in pred["test_name"].lower() or \
                             pred["test_name"].lower() in gt["test_name"].lower()
                             
                # Value match
                value_match = str(gt["value"]) == str(pred["value"])
                
                if name_match and value_match:
                    tp += 1
                    matched_preds[j] = True
                    matched_gt[i] = True
                    break
                    
        fp = len(predictions) - tp
        fn = len(ground_truth) - tp
        
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0
        f1 = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0
        
        return {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "true_positives": tp,
            "false_positives": fp,
            "false_negatives": fn
        }

    def run_suite(self, test_set_path):
        """
        Runs evaluation on a specific test set file.
        Format: [{"text": "...", "ground_truth": [...]}, ...]
        """
        with open(test_set_path, 'r') as f:
            test_set = json.load(f)
            
        # We'd import the real analyze_report here in a production loop
        from logic.analysis import analyze_report
        
        overall_results = []
        for item in test_set:
            analysis = analyze_report(item["text"])
            metrics = self.calculate_metrics(item["ground_truth"], analysis["entities"])
            overall_results.append(metrics)
            
        # Aggregate
        avg_f1 = sum(r["f1"] for r in overall_results) / len(overall_results)
        return {"average_f1": round(avg_f1, 4), "samples": len(overall_results)}

if __name__ == "__main__":
    # Example usage for mentor demo
    evaluator = ClinicalEvaluator()
    
    # Mock some data for demonstration
    gt = [{"test_name": "Glucose", "value": 110}]
    pred = [{"test_name": "Glucose Fasting", "value": 110}]
    
    results = evaluator.calculate_metrics(gt, pred)
    print(f"Extraction Accuracy Performance:")
    print(json.dumps(results, indent=2))
