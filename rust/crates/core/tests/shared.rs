use brightness_core::base;
use brightness_core::Curve;
use chrono::NaiveDateTime;

#[test]
fn calibration_sizes() {
    for n in [2, 3, 4, 5, 6, 9, 10, 11] {
        let curve = Curve {
            recorded_at: "2026-01-01T10:00:00".parse().unwrap(),
            points: (0..n)
                .map(|i| [20. + i as f64 * 20., 30. - i as f64 * 2.])
                .collect(),
        };
        assert_eq!(curve.valid(), matches!(n, 3 | 5 | 10));
        if curve.valid() {
            let restored: Curve =
                serde_json::from_slice(&serde_json::to_vec(&curve).unwrap()).unwrap();
            assert_eq!(restored.points, curve.points);
            assert!((restored.target(30., curve.recorded_at) - 29.).abs() < 1e-6);
        }
    }
}

#[test]
fn reference_targets() {
    let cases: Vec<(NaiveDateTime, f64, f64, f64, f64)> = serde_json::from_str(include_str!(
        "../../../../shared/test_cases/brightness.json"
    ))
    .unwrap();
    for (time, level, low, high, expected) in cases {
        assert!((base(level, [low, high], time) - expected).abs() < 1e-6);
    }
}
