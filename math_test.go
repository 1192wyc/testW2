package main

import "testing"

func TestDivide(t *testing.T) {
	cases := []struct {
		name      string
		a, b      int
		expectErr bool
	}{
		{"normal", 10, 2, false},
		{"div zero", 5, 0, true}, // 这里预期要返回 error
	}

	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, err := Divide(c.a, c.b)
			if c.expectErr && err == nil {
				t.Fatalf("case %s: expected error, got nil", c.name)
			}
		})
	}
}
